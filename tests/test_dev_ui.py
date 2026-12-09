"""The development UI forwards questions as the chosen directory user."""

import httpx
from fastapi.testclient import TestClient

from scripts import dev_ui


def test_ui_lists_directory_users_and_serves_the_page() -> None:
    client = TestClient(dev_ui.create_ui("http://127.0.0.1:1"))
    users = client.get("/users").json()
    assert {"sara.alharbi", "noura.alqahtani"} <= {u["user"] for u in users}
    assert "Muqran Knowledge Hub" in client.get("/").text


def test_ui_rejects_unknown_users_before_signing_anything() -> None:
    client = TestClient(dev_ui.create_ui("http://127.0.0.1:1"))
    response = client.post("/ask", json={"user": "mallory", "question": "q"})
    assert response.status_code == 400


def test_ui_reports_an_unreachable_api(monkeypatch) -> None:
    monkeypatch.setattr(dev_ui, "issue_token", lambda email, minutes: "t")
    client = TestClient(dev_ui.create_ui("http://127.0.0.1:1"))
    body = client.post("/ask", json={"user": "sara.alharbi", "question": "q"}).json()
    assert body["http_status"] == 0 and "not reachable" in body["error"]


def test_ui_forwards_the_question_with_a_bearer_token(monkeypatch) -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["Authorization"]
        seen["body"] = request.content
        return httpx.Response(200, json={"status": "answered"})

    monkeypatch.setattr(dev_ui, "issue_token", lambda email, minutes: f"tok-{email}")
    real = httpx.AsyncClient
    monkeypatch.setattr(
        dev_ui.httpx,
        "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(handler), **kw),
    )
    client = TestClient(dev_ui.create_ui("http://api"))
    body = client.post(
        "/ask", json={"user": "sara.alharbi", "question": "hello"}
    ).json()
    assert body["http_status"] == 200 and body["body"]["status"] == "answered"
    assert seen["auth"] == "Bearer tok-sara.alharbi@muqran.example"
    assert b'"question":"hello"' in seen["body"].replace(b" ", b"")
