from pathlib import Path

from sqlalchemy.orm import Session

from app.ingestion.connectors.filesystem import FilesystemConnector
from app.ingestion.synchronization import (
    get_or_create_source,
    synchronize_source,
)
from app.storage.postgres import engine


def main():
    root = Path.home() / "projects/muqran-knowledge-sources"

    totals = {
        "discovered": 0,
        "created": 0,
        "updated": 0,
        "unchanged": 0,
    }

    for name in ["corporate", "it", "operations"]:
        source_path = root / name
        connector = FilesystemConnector(source_path)

        with Session(engine) as session, session.begin():
            source = get_or_create_source(
                session=session,
                name=name,
                source_type="filesystem",
                base_uri=source_path.as_uri(),
            )

            stats = synchronize_source(
                session=session,
                source=source,
                connector=connector,
            )

        print(f"{name}: {stats}")

        for key in totals:
            totals[key] += stats[key]

    print(f"\nTotal: {totals}")


if __name__ == "__main__":
    main()
