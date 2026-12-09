import asyncio
import contextvars
import logging
import math
import time
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import Text, literal, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.api.schemas import (
    AskRequest,
    AskResponse,
    CitationOut,
    FeedbackRequest,
    MeResponse,
)
from app.api.services import ApiServices
from app.generation.service import Answer
from app.observability import (
    ANSWER_WARNINGS,
    ANSWERS,
    REJECTIONS,
    STAGE_SECONDS,
    request_id_var,
)
from app.security.identity import AuthorizationError, Principal
from app.security.limits import CapacityError
from app.security.tokens import AuthenticationError, InsufficientScopeError
from app.storage.models import AnswerFeedback, QueryAudit

logger = logging.getLogger("muqran.api")
router = APIRouter(prefix="/v1")


def services(request: Request) -> ApiServices:
    return request.app.state.services


Services = Annotated[ApiServices, Depends(services)]


def current_principal(
    svc: Services,
    authorization: Annotated[str | None, Header()] = None,
) -> Principal:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        REJECTIONS.labels("missing_token").inc()
        raise HTTPException(
            401, "Authentication required", {"WWW-Authenticate": "Bearer"}
        )
    try:
        claims = svc.verifier.verify(token.strip())
    except AuthenticationError as exc:
        REJECTIONS.labels("invalid_token").inc()
        logger.info("token rejected", extra={"fields": {"reason": str(exc)}})
        raise HTTPException(
            401, "Invalid or expired token", {"WWW-Authenticate": "Bearer"}
        ) from exc
    except InsufficientScopeError as exc:
        REJECTIONS.labels("insufficient_scope").inc()
        raise HTTPException(
            403,
            "Token not issued for this API",
            {"WWW-Authenticate": 'Bearer error="insufficient_scope"'},
        ) from exc
    try:
        return svc.directory.resolve(claims.subject)
    except AuthorizationError as exc:
        REJECTIONS.labels("unknown_or_disabled_user").inc()
        raise HTTPException(403, "Account not allowed") from exc


Authenticated = Annotated[Principal, Depends(current_principal)]


def rate_limited_principal(principal: Authenticated, svc: Services) -> Principal:
    allowed, retry_after = svc.rate_limiter.allow(str(principal.user_id))
    if not allowed:
        REJECTIONS.labels("rate_limited").inc()
        raise HTTPException(
            429,
            "Too many questions, please wait",
            {"Retry-After": str(retry_after)},
        )
    return principal


RateLimited = Annotated[Principal, Depends(rate_limited_principal)]


@router.get("/me", response_model=MeResponse)
def me(principal: Authenticated) -> MeResponse:
    return MeResponse(
        email=principal.email,
        display_name=principal.display_name,
        department=principal.department,
        groups=list(principal.groups),
    )


@router.post("/ask", response_model=AskResponse)
async def ask(body: AskRequest, principal: RateLimited, svc: Services) -> AskResponse:
    """Async on purpose: waiting for a generation slot happens on the gate's
    own threads, so a burst of questions never occupies the shared worker
    pool that authentication, feedback and health checks run on."""
    request_id = request_id_var.get()
    started = time.perf_counter()
    try:
        with svc.gate.admission(str(principal.user_id)):
            answer = await asyncio.get_running_loop().run_in_executor(
                svc.gate.executor,
                contextvars.copy_context().run,
                _generate,
                svc,
                body.question,
                list(principal.groups),
                time.perf_counter(),
            )
    except CapacityError as exc:
        REJECTIONS.labels("capacity_retry_too_early" if exc.early else "capacity").inc()
        raise HTTPException(
            503,
            "The assistant is busy, please retry",
            {"Retry-After": str(max(1, math.ceil(exc.retry_after)))},
        ) from exc

    # Membership may have changed while the request waited or generated:
    # re-read the directory and recheck every passage before release.
    try:
        current = await run_in_threadpool(svc.directory.resolve, principal.subject)
    except AuthorizationError:
        current = None
    if current is None:
        answer.warnings.append("account_disabled_during_generation")
    elif set(current.groups) != set(principal.groups):
        await run_in_threadpool(
            svc.answers.recheck_access, answer, list(current.groups)
        )
        principal = current
    total_ms = (time.perf_counter() - started) * 1000

    # No audit record, no answer: an answer that cannot be traced later is
    # not released.
    try:
        await run_in_threadpool(_audit, svc, request_id, principal, answer, total_ms)
    except Exception as exc:  # noqa: BLE001 - any failure withholds the answer
        # The exception text may contain bound values (question, groups):
        # only its type is logged.
        logger.error(
            "audit write failed", extra={"fields": {"error": type(exc).__name__}}
        )
        raise HTTPException(
            503, "Temporarily unavailable", {"Retry-After": "5"}
        ) from None

    if current is None:
        REJECTIONS.labels("unknown_or_disabled_user").inc()
        raise HTTPException(403, "Account not allowed")
    if answer.backend_failed:
        # An outage is not "the documents do not say": report it as one.
        REJECTIONS.labels("model_unavailable").inc()
        raise HTTPException(
            503, "The assistant is temporarily unavailable", {"Retry-After": "5"}
        )

    _record_metrics(answer, total_ms)
    logger.info(
        "answered",
        extra={
            "fields": {
                "user_id": str(principal.user_id),
                "status": answer.status,
                "citations": [c.external_id for c in answer.citations],
                "warnings": [w.split(":")[0] for w in answer.warnings],
                "retrieval_ms": round(answer.retrieval_ms, 1),
                "generation_ms": round(answer.generation_ms, 1),
                "total_ms": round(total_ms, 1),
                "prompt_tokens": answer.prompt_tokens,
                "output_tokens": answer.output_tokens,
            }
        },
    )
    return AskResponse(
        request_id=request_id,
        status=answer.status,
        answer=answer.text,
        language=answer.language,
        citations=[
            CitationOut(
                number=c.number,
                document_id=c.external_id,
                title=c.title,
                version=c.version_number,
                document_type=c.document_type,
                section=list(c.section),
            )
            for c in answer.citations
        ],
    )


def _generate(
    svc: ApiServices, question: str, groups: list[str], admitted_at: float
) -> Answer:
    with svc.gate:
        # Time spent in line for a generation slot: under load this, not
        # retrieval or the model call, is where most of the latency goes.
        STAGE_SECONDS.labels("queue").observe(time.perf_counter() - admitted_at)
        return svc.answers.answer(question, groups)


@router.post("/feedback", status_code=204)
def feedback(
    body: FeedbackRequest, principal: Authenticated, svc: Services
) -> Response:
    # One statement: the insert happens only if the audit row exists and
    # belongs to the caller, so there is no gap between check and insert.
    inserted = insert(AnswerFeedback).from_select(
        ["request_id", "user_id", "rating", "comment"],
        select(
            QueryAudit.request_id,
            QueryAudit.user_id,
            literal(body.rating),
            literal(body.comment, Text),
        ).where(
            QueryAudit.request_id == body.request_id,
            QueryAudit.user_id == principal.user_id,
        ),
    )
    statement = inserted.on_conflict_do_nothing(
        index_elements=["request_id", "user_id"]
    ).returning(AnswerFeedback.id)
    with Session(svc.engine) as session, session.begin():
        if session.scalar(statement) is not None:
            return Response(status_code=204)
        owned = session.scalar(
            select(QueryAudit.request_id).where(
                QueryAudit.request_id == body.request_id,
                QueryAudit.user_id == principal.user_id,
            )
        )
    # Someone else's request looks exactly like a missing one.
    if owned is None:
        raise HTTPException(404, "Unknown request")
    raise HTTPException(409, "Feedback already recorded")


def _audit(
    svc: ApiServices,
    request_id: str,
    principal: Principal,
    answer: Answer,
    total_ms: float,
) -> None:
    with Session(svc.engine) as session, session.begin():
        session.add(
            QueryAudit(
                request_id=request_id,
                user_id=principal.user_id,
                groups=list(principal.groups),
                question=answer.question,
                language=answer.language,
                status=answer.status,
                cited_documents=[c.external_id for c in answer.citations],
                retrieved_documents=sorted(
                    {p.chunk.external_id for p in answer.passages}
                ),
                warnings=answer.warnings,
                model=answer.model,
                index_generation=svc.index_generation,
                retrieval_ms=answer.retrieval_ms,
                generation_ms=answer.generation_ms,
                total_ms=total_ms,
                prompt_tokens=answer.prompt_tokens,
                output_tokens=answer.output_tokens,
            )
        )


def _record_metrics(answer: Answer, total_ms: float) -> None:
    ANSWERS.labels(answer.status).inc()
    for warning in answer.warnings:
        ANSWER_WARNINGS.labels(warning.split(":")[0]).inc()
    STAGE_SECONDS.labels("retrieval").observe(answer.retrieval_ms / 1000)
    if answer.generation_ms:
        STAGE_SECONDS.labels("generation").observe(answer.generation_ms / 1000)
    STAGE_SECONDS.labels("total").observe(total_ms / 1000)
