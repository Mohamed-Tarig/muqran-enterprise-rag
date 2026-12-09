from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_readiness_success(monkeypatch):
    monkeypatch.setattr("app.main.check_postgres", lambda: True)
    monkeypatch.setattr("app.main.check_qdrant", lambda: True)

    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {
            "postgres": True,
            "qdrant": True,
        },
    }


def test_readiness_qdrant_failure(monkeypatch):
    monkeypatch.setattr("app.main.check_postgres", lambda: True)

    def unavailable():
        raise ConnectionError("Qdrant unavailable")

    monkeypatch.setattr("app.main.check_qdrant", unavailable)

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"
    assert response.json()["checks"]["qdrant"] is False


def test_readiness_fails_when_serving_index_is_incomplete(monkeypatch):
    from types import SimpleNamespace

    from app.indexing.serving_check import IndexStatus

    monkeypatch.setattr("app.main.check_postgres", lambda: True)
    monkeypatch.setattr("app.main.check_qdrant", lambda: True)
    services = SimpleNamespace(
        index_check=lambda: IndexStatus(False, "active_versions_not_indexed", 3)
    )
    monkeypatch.setattr(app.state, "services", services, raising=False)

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json()["checks"]["index"] is False
    assert response.json()["details"]["index"]["missing_versions"] == 3
