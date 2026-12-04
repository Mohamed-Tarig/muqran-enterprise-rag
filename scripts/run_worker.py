import argparse
import logging
import time

from app.core.config import settings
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

    worker = IngestionWorker(
        engine=engine,
        artifact_store=artifact_store,
        timeout_seconds=settings.ingestion_job_timeout_seconds,
    )

    logger.info("Muqran Ingestion Worker initialized")
    logger.info("Artifact root: %s", settings.artifact_root)
    logger.info("Job timeout: %s seconds", worker.timeout_seconds)

    if args.dry_run:
        logger.info("Dry run completed. No jobs processed.")
        return

    try:
        while True:
            worker.recover_stale_jobs()

            result = worker.process_next_job()

            if result is not None:
                logger.info("Job result: %s", result)

            if args.once:
                break

            if result is None:
                time.sleep(args.poll_interval)

    except KeyboardInterrupt:
        logger.info("Worker stopped by user")

    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
