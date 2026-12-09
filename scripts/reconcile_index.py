"""Recompute active versions and sync Qdrant payload (ACL, is_active).

Run periodically (e.g. hourly): activates versions whose effective date has
arrived and repairs drift left by failed post-commit syncs.
"""

import logging
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import settings
from app.indexing.activation import reconcile_index
from app.indexing.factory import build_indexer
from app.storage.postgres import engine

logger = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s"
    )
    indexer = build_indexer(settings)
    try:
        with Session(engine) as session, session.begin():
            stats = reconcile_index(session, indexer.vector_index, datetime.now(UTC))
        logger.info("Reconciled %s: %s", indexer.generation.collection, stats)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
