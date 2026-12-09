import argparse
import logging
import time
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import settings
from app.indexing.activation import reconcile_index
from app.indexing.factory import build_indexer
from app.ingestion.worker import IngestionWorker
from app.storage.artifacts.local import LocalArtifactStore
from app.storage.postgres import engine

logger = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(description="Muqran Ingestion Worker")

    parser.add_argument(
        "--poll-interval",
        type=float,
        default=2.0,
    )

    parser.add_argument(
        "--once",
        action="store_true",
    )

    parser.add_argument(
        "--reconcile-interval",
        type=float,
        default=300.0,
        help="Seconds between index reconciliations (activates versions whose "
        "effective date arrived, repairs Qdrant drift); 0 disables",
    )

    parser.add_argument(
        "--drain",
        action="store_true",
        help="Process jobs until the queue is empty, then exit",
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
    )

    args = parser.parse_args()

    if args.poll_interval <= 0:
        parser.error("Poll interval must be positive")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    artifact_store = LocalArtifactStore(settings.artifact_root)

    indexer = build_indexer(settings)

    worker = IngestionWorker(
        engine=engine,
        artifact_store=artifact_store,
        timeout_seconds=settings.ingestion_job_timeout_seconds,
        indexer=indexer,
    )

    logger.info("Muqran Ingestion Worker initialized")
    logger.info("Index generation: %s", indexer.generation.name)
    logger.info("Collection: %s", indexer.generation.collection)
    logger.info("Artifact root: %s", settings.artifact_root)
    logger.info("Job timeout: %s seconds", worker.timeout_seconds)

    if args.dry_run:
        logger.info("Dry run completed. No jobs processed.")
        return

    def reconcile():
        try:
            with Session(engine) as session, session.begin():
                stats = reconcile_index(
                    session, indexer.vector_index, datetime.now(UTC)
                )
            logger.info("Index reconciled: %s", stats)
        except Exception:
            logger.exception("Index reconciliation failed; will retry")

    last_reconcile = float("-inf")

    try:
        while True:
            if (
                args.reconcile_interval > 0
                and time.monotonic() - last_reconcile >= args.reconcile_interval
            ):
                reconcile()
                last_reconcile = time.monotonic()

            worker.recover_stale_jobs()

            result = worker.process_next_job()

            if result is not None:
                logger.info("Job result: %s", result)

            if args.once or (args.drain and result is None):
                break

            if result is None:
                time.sleep(args.poll_interval)

    except KeyboardInterrupt:
        logger.info("Worker stopped by user")

    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
