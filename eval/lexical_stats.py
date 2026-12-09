"""Term statistics of the serving index, used to pin BM25's AVG_LENGTH.

uv run python -m eval.lexical_stats
"""

import statistics

from qdrant_client import models

from app.core.config import settings
from app.indexing.factory import build_indexer
from app.retrieval.lexical import AVG_LENGTH, tokenize


def main() -> None:
    index = build_indexer(settings).vector_index
    lengths, offset = [], None
    while True:
        points, offset = index.client.scroll(
            index.collection,
            scroll_filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="is_active", match=models.MatchValue(value=True)
                    )
                ]
            ),
            limit=1000,
            offset=offset,
            with_payload=True,
        )
        for point in points:
            p = point.payload
            trail = " > ".join(s for s in p["section_path"] if s != p["title"])
            text = "\n".join([p["external_id"], p["title"], trail, p["text"]])
            lengths.append(len(tokenize(text)))
        if offset is None:
            break
    print(
        f"chunks {len(lengths)}  mean {statistics.mean(lengths):.1f}  "
        f"median {statistics.median(lengths)}  min {min(lengths)}  "
        f"max {max(lengths)}  (pinned AVG_LENGTH {AVG_LENGTH})"
    )


if __name__ == "__main__":
    main()
