"""Query API: authentication, server-side groups, rate limits, capacity,
audit and feedback. The answer service is faked; its behavior is covered by
tests/test_generation.py."""

import time
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

from app.api.services import ApiServices
from app.generation.context import Passage
from app.generation.service import Answer, Citation
from app.main import create_app
from app.retrieval import RetrievedChunk
from app.security.identity import DirectoryResolver
from app.security.limits import GenerationGate, RateLimiter
from app.security.tokens import TokenVerifier
from app.storage.models import AnswerFeedback, GroupMembership, QueryAudit, User
from app.storage.postgres import database_url

ISSUER = "https://login.test/issuer"
AUDIENCE = "api://test"


def _keypair():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return private, public.decode()


PRIVATE, PUBLIC = _keypair()
OTHER_PRIVATE, _ = _keypair()


def token(subject, key=PRIVATE, **overrides):
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": subject,
        "iat": now,
        "exp": now + 600,
        **overrides,
    }
    return jwt.encode(claims, key, algorithm="RS256")


def auth(subject, **kwargs):
    return {"Authorization": f"Bearer {token(subject, **kwargs)}"}


class FakeAnswers:
    def __init__(self, during=None, backend_failed=False):
        self.calls = []
        self.rechecks = []
        self.during = during  # runs "while the model generates"
        self.backend_failed = backend_failed

    def recheck_access(self, answer, user_groups):
        self.rechecks.append(tuple(user_groups))
        if "hr_managers" not in user_groups:
            answer.status = "insufficient_evidence"
            answer.text = "not found"
            answer.citations = []
            answer.warnings.append("access_revoked_during_generation")

    def answer(self, question, user_groups):
        self.calls.append((question, tuple(user_groups)))
        if self.during:
            self.during()
        chunk = RetrievedChunk(
            chunk_id="c1",
            score=0.9,
            external_id="HR-POL-001",
            title="Leave Policy",
            version_number=2,
            text="G1 to G4 | 25 days",
            section_path=("Leave Policy", "Entitlement"),
            document_type="policy",
        )
        return Answer(
            question=question,
            language="en",
            status="answered",
            text="25 days.",
            citations=[
                Citation(
                    1, "HR-POL-001", "Leave Policy", 2, "policy", ("Entitlement",), "c1"
                )
            ],
            passages=[Passage(1, chunk)],
            warnings=[],
            model="fake",
            retrieval_ms=10.0,
            generation_ms=100.0,
            backend_failed=self.backend_failed,
        )


@pytest.fixture
def engine():
    engine = create_engine(database_url.set(database="muqran_test"))
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def users(engine):
    """Two active users and a disabled one, with unique subjects."""
    tag = uuid.uuid4().hex[:8]
    created = {}
    with Session(engine) as session, session.begin():
        for name, groups, active in [
            ("employee", ["all_employees"], True),
            ("hr", ["all_employees", "hr_managers"], True),
            ("former", ["all_employees"], False),
        ]:
            user = User(
                subject=f"{name}-{tag}",
                email=f"{name}-{tag}@muqran.example",
                display_name=name.title(),
                department="HR" if name == "hr" else "Sales",
                is_active=active,
            )
            session.add(user)
            session.flush()
            session.add_all(
                GroupMembership(user_id=user.id, group_name=g) for g in groups
            )
            created[name] = (user.id, user.subject)
    yield created
    ids = [uid for uid, _ in created.values()]
    with Session(engine) as session, session.begin():
        session.execute(delete(AnswerFeedback).where(AnswerFeedback.user_id.in_(ids)))
        session.execute(delete(QueryAudit).where(QueryAudit.user_id.in_(ids)))
        session.execute(delete(User).where(User.id.in_(ids)))


def make_client(engine, answers=None, per_minute=100, gate=None, scope=None):
    services = ApiServices(
        engine=engine,
        verifier=TokenVerifier(
            PUBLIC, issuer=ISSUER, audience=AUDIENCE, required_scope=scope
        ),
        directory=DirectoryResolver(engine),
        answers=answers or FakeAnswers(),
        rate_limiter=RateLimiter(per_minute),
        gate=gate or GenerationGate(2, 1.0),
        index_generation="test-generation",
    )
    return TestClient(create_app(services)), services


def subject(users, name):
    return users[name][1]


# --- authentication -------------------------------------------------------


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Basic abc"},
        {"Authorization": "Bearer not-a-jwt"},
    ],
)
def test_missing_or_malformed_token_is_401(engine, headers):
    client, services = make_client(engine)

    response = client.post("/v1/ask", json={"question": "q"}, headers=headers)

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert services.answers.calls == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"key": OTHER_PRIVATE},  # signed by someone else
        {"exp": int(time.time()) - 3600},  # expired
        {"aud": "api://another-app"},  # token for another API
        {"iss": "https://evil.example"},  # another issuer
    ],
)
def test_untrusted_token_is_401(engine, users, overrides):
    client, services = make_client(engine)

    response = client.post(
        "/v1/ask",
        json={"question": "q"},
        headers=auth(subject(users, "employee"), **overrides),
    )

    assert response.status_code == 401
    assert services.answers.calls == []


def test_unsigned_token_is_rejected(engine, users):
    client, _ = make_client(engine)
    unsigned = jwt.encode(
        {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "sub": subject(users, "hr"),
            "exp": int(time.time()) + 600,
        },
        key=None,
        algorithm="none",
    )

    response = client.get("/v1/me", headers={"Authorization": f"Bearer {unsigned}"})

    assert response.status_code == 401


def test_unknown_or_disabled_user_is_403(engine, users):
    client, _ = make_client(engine)

    assert client.get("/v1/me", headers=auth("nobody")).status_code == 403
    assert (
        client.get("/v1/me", headers=auth(subject(users, "former"))).status_code == 403
    )


# --- authorization comes from the directory -------------------------------


def test_groups_come_from_the_directory_not_the_request(engine, users):
    client, services = make_client(engine)

    response = client.post(
        "/v1/ask",
        json={"question": "Salary bands?", "groups": ["executives"]},
        headers=auth(subject(users, "employee"), groups=["executives"]),
    )

    # Extra body fields are refused outright; a token claim is ignored.
    assert response.status_code == 422
    response = client.post(
        "/v1/ask",
        json={"question": "Salary bands?"},
        headers=auth(subject(users, "employee"), groups=["executives"]),
    )
    assert response.status_code == 200
    assert services.answers.calls == [("Salary bands?", ("all_employees",))]


def test_group_removal_applies_to_the_next_request(engine, users):
    client, services = make_client(engine)
    hr_id, hr_subject = users["hr"]
    headers = auth(hr_subject)  # same token before and after

    client.post("/v1/ask", json={"question": "q1"}, headers=headers)
    with Session(engine) as session, session.begin():
        session.execute(
            delete(GroupMembership).where(
                GroupMembership.user_id == hr_id,
                GroupMembership.group_name == "hr_managers",
            )
        )
    client.post("/v1/ask", json={"question": "q2"}, headers=headers)

    assert [groups for _, groups in services.answers.calls] == [
        ("all_employees", "hr_managers"),
        ("all_employees",),
    ]


def test_me_shows_directory_identity(engine, users):
    client, _ = make_client(engine)

    body = client.get("/v1/me", headers=auth(subject(users, "hr"))).json()

    assert body["groups"] == ["all_employees", "hr_managers"]
    assert body["department"] == "HR"


# --- ask, audit, response shape -------------------------------------------


def test_ask_returns_answer_and_citations_without_passages(engine, users):
    client, _ = make_client(engine)

    response = client.post(
        "/v1/ask",
        json={"question": "Leave days?"},
        headers=auth(subject(users, "employee")),
    )

    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "answered"
    assert body["citations"][0]["document_id"] == "HR-POL-001"
    assert body["request_id"] == response.headers["X-Request-ID"]
    assert "passages" not in body and "warnings" not in body
    assert "G1 to G4" not in response.text  # raw passage text never leaves


def test_every_answer_is_audited(engine, users):
    client, _ = make_client(engine)
    user_id, user_subject = users["employee"]

    body = client.post(
        "/v1/ask", json={"question": "Leave days?"}, headers=auth(user_subject)
    ).json()

    with Session(engine) as session:
        row = session.get(QueryAudit, body["request_id"])
    assert row.user_id == user_id
    assert row.groups == ["all_employees"]
    assert row.question == "Leave days?"
    assert row.cited_documents == ["HR-POL-001"]
    assert row.retrieved_documents == ["HR-POL-001"]
    assert row.index_generation == "test-generation"


def test_answer_is_not_released_without_audit(engine, users, monkeypatch):
    client, _ = make_client(engine)

    def broken(*args, **kwargs):
        raise ConnectionError("database down")

    monkeypatch.setattr("app.api.routes._audit", broken)
    response = client.post(
        "/v1/ask",
        json={"question": "Leave days?"},
        headers=auth(subject(users, "employee")),
    )

    assert response.status_code == 503
    assert "25 days" not in response.text


@pytest.mark.parametrize("question", ["", "x" * 1001])
def test_question_length_is_validated(engine, users, question):
    client, services = make_client(engine)

    response = client.post(
        "/v1/ask", json={"question": question}, headers=auth(subject(users, "employee"))
    )

    assert response.status_code == 422
    assert services.answers.calls == []


# --- abuse and capacity ---------------------------------------------------


def test_rate_limit_is_per_user(engine, users):
    client, _ = make_client(engine, per_minute=2)
    employee, hr = auth(subject(users, "employee")), auth(subject(users, "hr"))

    codes = [
        client.post("/v1/ask", json={"question": "q"}, headers=employee).status_code
        for _ in range(3)
    ]
    other = client.post("/v1/ask", json={"question": "q"}, headers=hr)

    assert codes == [200, 200, 429]
    assert other.status_code == 200


def test_rate_limited_response_has_retry_after(engine, users):
    client, _ = make_client(engine, per_minute=1)
    headers = auth(subject(users, "employee"))

    client.post("/v1/ask", json={"question": "q"}, headers=headers)
    response = client.post("/v1/ask", json={"question": "q"}, headers=headers)

    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) >= 1


def test_full_generation_capacity_returns_503(engine, users):
    gate = GenerationGate(1, 0.05)
    client, services = make_client(engine, gate=gate)

    with gate:  # the only slot is taken
        response = client.post(
            "/v1/ask", json={"question": "q"}, headers=auth(subject(users, "employee"))
        )

    assert response.status_code == 503
    assert services.answers.calls == []


def test_token_bucket_refills():
    now = [0.0]
    limiter = RateLimiter(per_minute=60, clock=lambda: now[0])

    assert all(limiter.allow("u")[0] for _ in range(60))
    allowed, wait = limiter.allow("u")
    assert not allowed and 0 < wait <= 1
    now[0] += 1.0
    assert limiter.allow("u")[0]


# --- feedback -------------------------------------------------------------


def test_feedback_on_own_answer(engine, users):
    client, _ = make_client(engine)
    headers = auth(subject(users, "employee"))
    request_id = client.post("/v1/ask", json={"question": "q"}, headers=headers).json()[
        "request_id"
    ]

    first = client.post(
        "/v1/feedback",
        json={"request_id": request_id, "rating": -1, "comment": "wrong"},
        headers=headers,
    )
    again = client.post(
        "/v1/feedback", json={"request_id": request_id, "rating": 1}, headers=headers
    )

    assert first.status_code == 204
    assert again.status_code == 409
    with Session(engine) as session:
        rating = session.scalar(
            select(AnswerFeedback.rating).where(AnswerFeedback.request_id == request_id)
        )
    assert rating == -1


def test_feedback_on_someone_elses_answer_is_404(engine, users):
    client, _ = make_client(engine)
    request_id = client.post(
        "/v1/ask", json={"question": "q"}, headers=auth(subject(users, "hr"))
    ).json()["request_id"]

    response = client.post(
        "/v1/feedback",
        json={"request_id": request_id, "rating": 1},
        headers=auth(subject(users, "employee")),
    )

    assert response.status_code == 404


def test_metrics_endpoint_has_no_question_text(engine, users):
    client, _ = make_client(engine)
    client.post(
        "/v1/ask",
        json={"question": "secret-question-marker"},
        headers=auth(subject(users, "employee")),
    )

    metrics = client.get("/metrics").text

    assert "muqran_answers_total" in metrics
    assert "secret-question-marker" not in metrics


# --- review fixes ------------------------------------------------------------


@pytest.mark.parametrize(
    ("scp", "expected"),
    [
        (None, 403),
        ("Other.Read", 403),
        ("Knowledge.Ask", 200),
        ("a Knowledge.Ask", 200),
    ],
)
def test_token_must_carry_the_api_scope(engine, users, scp, expected):
    client, _ = make_client(engine, scope="Knowledge.Ask")
    claims = {} if scp is None else {"scp": scp}

    response = client.get("/v1/me", headers=auth(subject(users, "employee"), **claims))

    assert response.status_code == expected


def _remove_hr_group(engine, user_id):
    def remove():
        with Session(engine) as session, session.begin():
            session.execute(
                delete(GroupMembership).where(
                    GroupMembership.user_id == user_id,
                    GroupMembership.group_name == "hr_managers",
                )
            )

    return remove


def test_group_removed_during_generation_withholds_the_answer(engine, users):
    hr_id, hr_subject = users["hr"]
    answers = FakeAnswers(during=_remove_hr_group(engine, hr_id))
    client, _ = make_client(engine, answers=answers)

    body = client.post(
        "/v1/ask", json={"question": "G5 salary?"}, headers=auth(hr_subject)
    ).json()

    assert answers.rechecks == [("all_employees",)]
    assert body["status"] == "insufficient_evidence"
    assert body["citations"] == []
    with Session(engine) as session:
        row = session.get(QueryAudit, body["request_id"])
    assert row.groups == ["all_employees"]  # the groups at release
    assert "access_revoked_during_generation" in row.warnings


def test_account_disabled_during_generation_gets_no_answer(engine, users):
    user_id, user_subject = users["employee"]

    def disable():
        with Session(engine) as session, session.begin():
            session.get(User, user_id).is_active = False

    client, _ = make_client(engine, answers=FakeAnswers(during=disable))
    response = client.post(
        "/v1/ask", json={"question": "q"}, headers=auth(user_subject)
    )

    assert response.status_code == 403
    assert "25 days" not in response.text
    with Session(engine) as session:
        warnings = session.scalar(
            select(QueryAudit.warnings).where(QueryAudit.user_id == user_id)
        )
    assert "account_disabled_during_generation" in warnings


def test_model_outage_is_503_not_an_abstention(engine, users):
    client, _ = make_client(engine, answers=FakeAnswers(backend_failed=True))

    response = client.post(
        "/v1/ask", json={"question": "q"}, headers=auth(subject(users, "employee"))
    )

    assert response.status_code == 503
    assert response.headers["Retry-After"]


def test_full_waiting_line_is_rejected_immediately(engine, users):
    gate = GenerationGate(1, 30.0, max_waiting=0)
    client, services = make_client(engine, gate=gate)

    started = time.perf_counter()
    with gate.admission():  # the only place in line is taken
        response = client.post(
            "/v1/ask", json={"question": "q"}, headers=auth(subject(users, "employee"))
        )

    assert response.status_code == 503
    assert time.perf_counter() - started < 5  # did not wait for the timeout
    assert services.answers.calls == []


def test_retry_before_retry_after_is_refused_without_a_place_in_line(engine, users):
    now = [0.0]
    gate = GenerationGate(
        1, 30.0, max_waiting=0, retry_after_seconds=5, clock=lambda: now[0]
    )
    client, services = make_client(engine, gate=gate)
    employee = auth(subject(users, "employee"))

    with gate.admission():  # full
        first = client.post("/v1/ask", json={"question": "q"}, headers=employee)
    assert first.status_code == 503 and first.headers["Retry-After"] == "5"

    # The line is free again, but this caller was told to wait 5 seconds.
    now[0] = 2.0
    early = client.post("/v1/ask", json={"question": "q"}, headers=employee)
    assert early.status_code == 503
    assert early.headers["Retry-After"] == "3"
    assert services.answers.calls == []

    # Someone else is not affected by that caller's back-off.
    other = client.post(
        "/v1/ask", json={"question": "q"}, headers=auth(subject(users, "hr"))
    )
    assert other.status_code == 200

    now[0] = 5.0
    on_time = client.post("/v1/ask", json={"question": "q"}, headers=employee)
    assert on_time.status_code == 200


def test_audit_failure_log_has_no_question_text(engine, users, monkeypatch, caplog):
    client, _ = make_client(engine)

    def broken(*args, **kwargs):
        raise ValueError("INSERT ... parameters: secret-question-marker")

    monkeypatch.setattr("app.api.routes._audit", broken)
    with caplog.at_level("DEBUG"):
        response = client.post(
            "/v1/ask",
            json={"question": "secret-question-marker"},
            headers=auth(subject(users, "employee")),
        )

    assert response.status_code == 503
    assert response.headers["Retry-After"]
    assert "secret-question-marker" not in caplog.text
    assert all(r.exc_info is None for r in caplog.records)


def test_oversized_body_is_413_before_authentication(engine):
    client, services = make_client(engine)

    declared = client.post("/v1/ask", content=b"x" * 20_000)

    def chunks():
        for _ in range(20):
            yield b"x" * 1_000

    streamed = client.post("/v1/ask", content=chunks())

    assert declared.status_code == 413
    assert streamed.status_code == 413
    assert services.answers.calls == []


def test_unhandled_error_still_returns_request_id(engine, users):
    def crash():
        raise RuntimeError("boom with secret-question-marker")

    client, _ = make_client(engine, answers=FakeAnswers(during=crash))
    response = client.post(
        "/v1/ask", json={"question": "q"}, headers=auth(subject(users, "employee"))
    )

    assert response.status_code == 500
    assert response.headers["X-Request-ID"]
    assert "secret-question-marker" not in response.text


def test_retry_after_is_rounded_up():
    now = [0.0]
    limiter = RateLimiter(per_minute=40, clock=lambda: now[0])
    for _ in range(40):
        limiter.allow("u")

    allowed, wait = limiter.allow("u")

    assert not allowed
    assert wait == 2  # 1.5 s rounded up, never down
