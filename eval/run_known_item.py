"""Known-item retrieval: a query that names a document ID must find it.

Employees and support staff refer to documents by ID ("what does HR-POL-003
say?", "OPS-MTX-001"). Embeddings represent meaning, not exact strings, so
this is where a lexical index matters. The QA set has almost no such
questions, so this probe measures it separately: every document, three query
templates (bare ID, English, Arabic), as a user who can read everything.

    uv run python -m eval.run_known_item [--translate qwen3:8b]
"""

import argparse
import json
from datetime import UTC, datetime

from app.core.config import settings
from app.indexing.factory import build_indexer
from app.retrieval import HybridRetriever, PostgresAccessGuard
from app.storage.postgres import engine
from eval.compare_retrieval import mcnemar_p
from eval.run_retrieval import RESULTS
from scripts.build_corpus import load_catalog

TEMPLATES = ("{id}", "What does {id} say?", "ما محتوى {id}؟")


def probe(retriever, documents, groups) -> dict[tuple[str, str], bool]:
    """Top-1 hit per (document, template)."""
    hits = {}
    for template in TEMPLATES:
        for doc in documents:
            got = retriever.retrieve(template.format(id=doc.external_id), groups, 5)
            hits[(doc.external_id, template)] = (
                bool(got) and got[0].external_id == doc.external_id
            )
    return hits


def indexed_ids(index) -> set[str]:
    ids, offset = set(), None
    while True:
        points, offset = index.client.scroll(
            index.collection, limit=1000, offset=offset, with_payload=["external_id"]
        )
        ids.update(p.payload["external_id"] for p in points if p.payload)
        if offset is None:
            return ids


def compare(baseline: dict, hits: dict) -> dict:
    """Per query and per document. The three templates of one document are
    not independent, so the significance test counts documents: a document
    improves if more of its templates hit, worsens if fewer."""
    b = sum(baseline[k] and not hits[k] for k in hits)
    c = sum(hits[k] and not baseline[k] for k in hits)
    docs = {d for d, _ in hits}
    score = {d: sum(hits[(d, t)] for t in TEMPLATES) for d in docs}
    base = {d: sum(baseline[(d, t)] for t in TEMPLATES) for d in docs}
    worse = sum(score[d] < base[d] for d in docs)
    better = sum(score[d] > base[d] for d in docs)
    return {
        "top1": round(sum(hits.values()) / len(hits), 3),
        "queries": len(hits),
        "documents": len(docs),
        "queries_lost_gained": f"{b}/{c}",
        "documents_worse_better": f"{worse}/{better}",
        "p_documents": float(f"{mcnemar_p(worse, better):.2g}"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--translate", help="LLM for bilingual query expansion")
    args = parser.parse_args()

    indexer = build_indexer(settings)
    catalog = load_catalog()
    # Coverage is separate from ranking: a document with no text layer (a
    # scanned form) cannot be found by any retriever.
    present = indexed_ids(indexer.vector_index)
    documents = [d for d in catalog if d.external_id in present]
    not_indexed = sorted(d.external_id for d in catalog if d.external_id not in present)
    groups = sorted({d.access_group for d in catalog} | {"all_employees"})
    translator = None
    if args.translate:
        from app.retrieval.expansion import build_translator

        # Same client settings as serving; cached only to save repeat calls.
        translator = build_translator(
            args.translate,
            settings.ollama_url,
            settings.translation_timeout_seconds,
            cache_size=1024,
        )

    configs = [("dense", None), ("hybrid", None), ("auto", None)]
    if translator:
        configs.append(("hybrid", translator))
    runs = {}
    for mode, expand in configs:
        retriever = HybridRetriever(
            indexer.embedder,
            indexer.vector_index,
            PostgresAccessGuard(engine),
            mode=mode,
            translator=expand,
        )
        runs[retriever.name] = probe(retriever, documents, groups)

    baseline = runs["dense"]
    summary = {name: compare(baseline, hits) for name, hits in runs.items()}
    report = {
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "generation": indexer.generation.name,
        "not_indexed": not_indexed,
        "summary": summary,
        "misses": {
            name: sorted(f"{d} | {t}" for (d, t), ok in hits.items() if not ok)
            for name, hits in runs.items()
        },
    }
    out = RESULTS / "known_item.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"not_indexed": not_indexed, **summary}, indent=2))
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
