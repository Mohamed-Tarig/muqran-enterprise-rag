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
