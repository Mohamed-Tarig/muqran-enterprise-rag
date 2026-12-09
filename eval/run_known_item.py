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


def probe(retriever, documents, groups) -> dict[str, bool]:
    """Top-1 hit per (template, document)."""
    hits = {}
    for template in TEMPLATES:
        for doc in documents:
            query = template.format(id=doc.external_id)
            got = retriever.retrieve(query, groups, 5)
            hits[query] = bool(got) and got[0].external_id == doc.external_id
    return hits


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--translate", help="LLM for bilingual query expansion")
    args = parser.parse_args()

    indexer = build_indexer(settings)
    documents = load_catalog()
    groups = sorted({d.access_group for d in documents} | {"all_employees"})
    translator = None
    if args.translate:
        from app.generation import OllamaChat
        from app.retrieval.expansion import QueryTranslator

        translator = QueryTranslator(
            OllamaChat(
                args.translate, base_url=settings.ollama_url, max_output_tokens=128
            )
        )

    configs = [("dense", None), ("hybrid", None)]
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
    summary = {}
    for name, hits in runs.items():
        b = sum(baseline[q] and not hits[q] for q in hits)
        c = sum(hits[q] and not baseline[q] for q in hits)
        summary[name] = {
            "top1": round(sum(hits.values()) / len(hits), 3),
            "queries": len(hits),
            "vs_dense": f"{b}/{c}, p={mcnemar_p(b, c):.2g}",
        }
    report = {
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "generation": indexer.generation.name,
        "summary": summary,
        "misses": {
            n: sorted(q for q, ok in h.items() if not ok) for n, h in runs.items()
        },
    }
    out = RESULTS / "known_item.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
