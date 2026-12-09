"""Evaluate retrieval on the Muqran QA set.

Production generation (the collection the worker fills)::

    uv run python -m eval.run_retrieval --label baseline

Experiment generation, built from the active versions in PostgreSQL into a
separate ``exp__*`` collection, without touching the serving index::

    uv run python -m eval.run_retrieval --build --prefix exp \\
        --chunker recursive --model bge-m3 --no-context --label recursive-bge

Hybrid search needs a generation with BM25 vectors (``--lexical``); then
``--mode`` picks dense, lexical or hybrid, and ``--rerank`` adds a
cross-encoder::

    uv run python -m eval.run_retrieval --build --prefix exp --lexical \
        --mode hybrid --label hybrid
    uv run --extra rerank python -m eval.run_retrieval --prefix exp --lexical \
        --mode hybrid --rerank BAAI/bge-reranker-v2-m3 --label hybrid-rerank
"""

import argparse
import json
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.indexing.factory import build_indexer
from app.indexing.indexer import Indexer, VersionMetadata
from app.ingestion.parsed_artifacts import load_parsed_document
from app.retrieval import HybridRetriever, PostgresAccessGuard
from app.storage.artifacts.local import LocalArtifactStore
from app.storage.models import Document, DocumentVersion
from app.storage.postgres import engine
from eval.retrieval.metrics import evaluate_question, summarize
from scripts.build_corpus import load_catalog

DATASET = Path(__file__).parent / "datasets" / "muqran_qa_v1.jsonl"
RESULTS = Path(__file__).parent / "results"
KS = (1, 3, 5, 10)


def load_dataset(path: Path = DATASET) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def catalog_acl() -> dict[str, set[str]]:
    """Ground-truth ACL from the corpus catalog, independent of the system
    under test, so a wrong ACL in the index shows up as a leak."""
    return {doc.external_id: {doc.access_group} for doc in load_catalog()}


def expected_versions(as_of: datetime) -> dict[str, int]:
    """Version number that should be served for each document at ``as_of``:
    the newest revision already published and in effect.

    Assumes version numbers follow revision order, which holds when the
    snapshots are synced chronologically (as in the documented timeline).
    """
    expected = {}
    for doc in load_catalog():
        revisions = sorted(doc.revisions, key=lambda r: r.source_updated_at)
        in_effect = [
            number
            for number, revision in enumerate(revisions, start=1)
            if revision.source_updated_at <= as_of
            and (revision.effective_from is None or revision.effective_from <= as_of)
        ]
        if in_effect:
            expected[doc.external_id] = in_effect[-1]
    return expected


def build_from_active_versions(indexer: Indexer) -> dict:
    """Index every document's active version into the indexer's collection."""
    store = LocalArtifactStore(settings.artifact_root)
    indexer.vector_index.delete_collection()
    indexer.ensure_ready()

    started = time.perf_counter()
    chunks = 0
    with Session(engine) as session:
        rows = session.execute(
            select(Document, DocumentVersion).join(
                DocumentVersion, DocumentVersion.id == Document.active_version_id
            )
        ).all()
        for document, version in rows:
            parsed = load_parsed_document(version.parsed_artifact_uri, store)
            metadata = VersionMetadata(
                document_id=document.id,
                version_id=version.id,
                version_number=version.version_number,
                external_id=document.external_id,
                title=document.title,
                department=document.department,
                language=version.language,
                document_type=document.document_type,
                access_groups=list(document.access_groups),
                effective_from=version.effective_from,
                is_active=True,
            )
            chunks += len(indexer.index_version(metadata, parsed))

    return {
        "documents": len(rows),
        "chunks": chunks,
        "build_seconds": round(time.perf_counter() - started, 2),
    }


def run(retriever: HybridRetriever, dataset: list[dict], top_k: int) -> list:
    acl = catalog_acl()
    ks = tuple(k for k in KS if k <= top_k)
    retriever.retrieve("warm-up query", ["all_employees"], top_k)  # load model

    versions_by_date: dict[str, dict[str, int]] = {}
    results = []
    for record in dataset:
        as_of = record["as_of"]
        if as_of not in versions_by_date:
            end_of_day = datetime.fromisoformat(as_of).replace(
                hour=23, minute=59, tzinfo=UTC
            )
            versions_by_date[as_of] = expected_versions(end_of_day)

        started = time.perf_counter()
        chunks = retriever.retrieve(record["question"], record["user_groups"], top_k)
        latency_ms = (time.perf_counter() - started) * 1000
        results.append(
            evaluate_question(
                record, chunks, acl, ks, latency_ms, versions_by_date[as_of]
            )
        )
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--label", required=True)
    parser.add_argument("--chunker")
    parser.add_argument("--model")
    parser.add_argument("--no-context", action="store_true")
    parser.add_argument("--max-chars", type=int, help="Chunk size override")
    parser.add_argument("--prefix", help="Collection prefix (e.g. exp)")
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--lexical", action="store_true", help="BM25 generation")
    parser.add_argument(
        "--mode", default="dense", choices=("dense", "lexical", "hybrid", "auto")
    )
    parser.add_argument("--candidates", type=int, default=30)
    parser.add_argument(
        "--rerank", help="Cross-encoder model, e.g. BAAI/bge-reranker-v2-m3"
    )
    parser.add_argument("--rerank-candidates", type=int, default=20)
    parser.add_argument("--translate", help="LLM for bilingual query expansion")
    args = parser.parse_args()

    config = settings
    if args.max_chars:
        config = settings.model_copy(update={"chunk_max_chars": args.max_chars})
        if not args.prefix:
            parser.error("--max-chars changes chunks; use an experiment --prefix")

    indexer = build_indexer(
        config,
        chunker_name=args.chunker,
        embedding_model=args.model,
        contextual_header=False if args.no_context else None,
        collection_prefix=args.prefix,
        lexical=args.lexical or None,
    )
    serving = build_indexer(settings).generation.collection
    if args.build:
        # Building deletes and refills the target collection: never the one
        # that serves users.
        if not args.prefix or indexer.generation.collection == serving:
            parser.error("--build needs an experiment --prefix (not the serving one)")
        build = build_from_active_versions(indexer)
    else:
        build = None

    reranker = None
    if args.rerank:
        from app.retrieval.rerank import CrossEncoderReranker

        reranker = CrossEncoderReranker(args.rerank)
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
    retriever = HybridRetriever(
        indexer.embedder,
        indexer.vector_index,
        PostgresAccessGuard(engine),
        mode=args.mode,
        candidates=args.candidates,
        reranker=reranker,
        rerank_candidates=args.rerank_candidates,
        translator=translator,
    )
    results = run(retriever, load_dataset(), args.top_k)
    summary = summarize(results, tuple(k for k in KS if k <= args.top_k))

    report = {
        "label": args.label,
        "generation": indexer.generation.name,
        "retriever": retriever.name,
        "rerank_model": args.rerank,
        "translate_model": args.translate,
        "collection": indexer.generation.collection,
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "build": build,
        "summary": summary,
        "questions": [asdict(r) for r in results],
    }
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"retrieval_{args.label}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    headline = {k: v for k, v in summary.items() if not isinstance(v, dict)}
    print(json.dumps({"label": args.label, "build": build, **headline}, indent=2))
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
