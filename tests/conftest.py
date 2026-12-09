import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.storage.artifacts.local import LocalArtifactStore
from app.storage.postgres import database_url


@pytest.fixture
def db_session():
    test_url = database_url.set(database="muqran_test")
    test_engine = create_engine(test_url)

    try:
        with test_engine.connect() as connection:
            transaction = connection.begin()
            session = Session(bind=connection)

            try:
                yield session
            finally:
                session.close()

                if transaction.is_active:
                    transaction.rollback()
    finally:
        test_engine.dispose()


@pytest.fixture
def artifact_store(tmp_path):
    return LocalArtifactStore(tmp_path / "artifacts")


@pytest.fixture
def qdrant_client():
    from qdrant_client import QdrantClient

    from app.core.config import settings

    client = QdrantClient(url=settings.qdrant_url, timeout=10)
    try:
        client.get_collections()
    except Exception:  # noqa: BLE001 - any connection failure means skip
        pytest.skip("Qdrant is not reachable")

    try:
        yield client
    finally:
        client.close()


@pytest.fixture
def test_collection_prefix(qdrant_client):
    """Unique collection prefix per test; collections are dropped afterwards."""
    from uuid import uuid4

    prefix = f"test-{uuid4().hex[:8]}"
    try:
        yield prefix
    finally:
        for collection in qdrant_client.get_collections().collections:
            if collection.name.startswith(prefix):
                qdrant_client.delete_collection(collection.name)
