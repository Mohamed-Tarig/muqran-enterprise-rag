import logging
import time
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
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
from app.security.tokens import AuthenticationError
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
            {"Retry-After": str(max(1, round(retry_after)))},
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
def ask(body: AskRequest, principal: RateLimited, svc: Services) -> AskResponse:
    request_id = request_id_var.get()
    started = time.perf_counter()
    try:
        with svc.gate:
            answer = svc.answers.answer(body.question, list(principal.groups))
    except CapacityError as exc:
        REJECTIONS.labels("capacity").inc()
        raise HTTPException(
            503, "The assistant is busy, please retry", {"Retry-After": "5"}
        ) from exc
    total_ms = (time.perf_counter() - started) * 1000

    # No audit record, no answer: an answer that cannot be traced later is
    # not released.
    try:
        _audit(svc, request_id, principal, answer, total_ms)
    except Exception as exc:
        logger.exception("audit write failed")
        raise HTTPException(503, "Temporarily unavailable") from exc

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


@router.post("/feedback", status_code=204)
def feedback(
    body: FeedbackRequest, principal: Authenticated, svc: Services
) -> Response:
    with Session(svc.engine) as session, session.begin():
        owner = session.scalar(
            select(QueryAudit.user_id).where(QueryAudit.request_id == body.request_id)
        )
        # Someone else's request looks exactly like a missing one.
        if owner != principal.user_id:
            raise HTTPException(404, "Unknown request")
        session.add(
            AnswerFeedback(
                request_id=body.request_id,
                user_id=principal.user_id,
                rating=body.rating,
                comment=body.comment,
            )
        )
        try:
            session.flush()
        except IntegrityError as exc:
            raise HTTPException(409, "Feedback already recorded") from exc
    return Response(status_code=204)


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
