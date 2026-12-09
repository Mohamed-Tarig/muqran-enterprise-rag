import argparse
import logging

from sqlalchemy.orm import Session

from app.ingestion.backfill import enqueue_backfill
from app.ingestion.pipeline import CURRENT_TARGET_STAGE, SUPPORTED_TARGET_STAGES
from app.storage.postgres import engine

logger = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(
        description="Enqueue jobs for document versions below a pipeline stage"
    )
    parser.add_argument(
        "--target",
        choices=SUPPORTED_TARGET_STAGES,
        default=CURRENT_TARGET_STAGE,
    )
    parser.add_argument(
        "--include-failed",
        action="store_true",
        help="Also re-queue versions whose previous processing failed",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    try:
        with Session(engine) as session, session.begin():
            stats = enqueue_backfill(
                session,
                target_stage=args.target,
                include_failed=args.include_failed,
            )
        logger.info("Backfill (target=%s): %s", args.target, stats)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
