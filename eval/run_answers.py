"""End-to-end evaluation: retrieval + generation + validation.

    uv run python -m eval.run_answers --label qwen3-4b --model qwen3:4b

Phase 1 answers every question with the serving index and the chosen
generation model. Phase 2 grades answerable, non-abstained answers with a
judge model. Phases are separate so the GPU is not swapping models per
question.
"""

import argparse
import hashlib
import json
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from app.core.config import settings
from app.embeddings import EmbeddingError
from app.generation import AnswerService, OllamaChat
from app.generation.llm import GenerationError
from app.generation.service import INSUFFICIENT
from app.generation.validation import numbers
from app.indexing.factory import build_indexer
from app.retrieval import DenseRetriever, PostgresAccessGuard
from app.storage.postgres import engine
from eval.answers.judge import judge
from eval.answers.metrics import (
    AnswerResult,
    evaluate_answer,
    expected_status,
    key_facts,
    stale_values,
    summarize_answers,
)
from eval.run_retrieval import (
    DATASET,
    RESULTS,
    catalog_acl,
    expected_versions,
    load_dataset,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--label", required=True)
    parser.add_argument("--model", default=settings.generation_model)
    parser.add_argument("--think", action="store_true")
    parser.add_argument("--judge-model", default=settings.judge_model)
    parser.add_argument("--no-judge", action="store_true")
    parser.add_argument("--top-k", type=int, default=6)
    parser.add_argument("--limit", type=int, help="First N questions (smoke test)")
    parser.add_argument(
        "--rejudge",
        action="store_true",
        help="Grade the saved answers of --label again instead of generating",
    )
    args = parser.parse_args()

    if args.rejudge:
        rejudge(args.label, args.judge_model)
        return

    indexer = build_indexer(settings)
    retriever = DenseRetriever(
        indexer.embedder, indexer.vector_index, PostgresAccessGuard(engine)
    )
    llm = OllamaChat(args.model, base_url=settings.ollama_url, think=args.think)
    service = AnswerService(retriever, llm, top_k=args.top_k)

    dataset = load_dataset()[: args.limit]
    versions = expected_versions(datetime(2026, 12, 9, 23, 59, tzinfo=UTC))

    service.answer("warm-up", ["all_employees"])
    acl = catalog_acl()
    results = []
    for record in dataset:
        answer = answer_with_retry(service, record)
        results.append(evaluate_answer(record, answer, versions, acl))
        print(f"{record['id']} {answer.status:22} {answer.text[:90]!r}", flush=True)

    report = {
        "label": args.label,
        "generation_model": args.model,
        "think": args.think,
        "judge_model": None,
        "index_generation": indexer.generation.name,
        "top_k": args.top_k,
        "dataset_sha256": dataset_hash(),
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "summary": summarize_answers(results),
        "answers": [asdict(r) for r in results],
    }
    # Saved before grading: a judge failure must not cost the generation run.
    out = save(args.label, report)
    print(f"Saved {out}")

    if args.no_judge:
        print_headline(args.label, report["summary"])
    else:
        rejudge(args.label, args.judge_model)


def dataset_hash() -> str:
    return hashlib.sha256(DATASET.read_bytes()).hexdigest()


def report_path(label: str) -> Path:
    return RESULTS / f"answers_{label}.json"


def save(label: str, report: dict) -> Path:
    RESULTS.mkdir(exist_ok=True)
    path = report_path(label)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def print_headline(label: str, summary: dict) -> None:
    headline = {k: v for k, v in summary.items() if not isinstance(v, dict)}
    print(json.dumps({"label": label, **headline}, indent=2, ensure_ascii=False))


def answer_with_retry(service: AnswerService, record: dict, attempts: int = 3):
    """A backend restart (e.g. the model server killed for memory) should cost
    one question a retry, not the whole run."""
    for attempt in range(1, attempts + 1):
        try:
            return service.answer(record["question"], record["user_groups"])
        except EmbeddingError:
            if attempt == attempts:
                raise
            time.sleep(15 * attempt)
    raise AssertionError("unreachable")


def grade(results: list[AnswerResult], dataset: list[dict], judge_model: str) -> None:
    judge_llm = OllamaChat(judge_model, base_url=settings.ollama_url)
    by_id = {r["id"]: r for r in dataset}
    for result in results:
        record = by_id[result.id]
        if not result.answerable or "version_history" in result.requires:
            continue
        if result.status == INSUFFICIENT:
            result.judge = {"verdict": "incorrect", "reason": "abstained"}
            continue
        try:
            result.judge = judge(
                judge_llm, record["question"], record["expected_answer"], result.answer
            )
        except GenerationError as exc:
            # Missing data, not a wrong answer; excluded from the accuracy.
            result.judge = {"verdict": "error", "reason": str(exc)[:200]}


def refresh_from_dataset(results: list[AnswerResult], dataset: list[dict]) -> None:
    """Re-derive every dataset-dependent field that does not need the
    retrieved passages, so a metric fix applies to saved runs without
    regenerating them."""
    by_id = {r["id"]: r for r in dataset}
    for result in results:
        record = by_id[result.id]
        found = numbers(result.answer)
        facts = key_facts(record)
        result.expected_status = expected_status(record)
        result.key_facts = sorted(facts)
        result.facts_found = sorted(facts & found)
        stale = stale_values(record)
        result.stale_values_used = sorted(stale & found)
        result.has_distractors = bool(stale)


def rejudge(label: str, judge_model: str) -> None:
    report = json.loads(report_path(label).read_text(encoding="utf-8"))
    saved_hash = report.get("dataset_sha256")
    if saved_hash and saved_hash != dataset_hash():
        raise SystemExit(
            f"{label} was generated against another dataset revision; "
            "regenerate instead of rejudging (citation and leak fields would "
            "mix two revisions)."
        )
    results = [AnswerResult(**a) for a in report["answers"]]
    dataset = load_dataset()
    refresh_from_dataset(results, dataset)
    grade(results, dataset, judge_model)
    report["judge_model"] = judge_model
    report["summary"] = summarize_answers(results)
    report["answers"] = [asdict(r) for r in results]
    save(label, report)
    print_headline(label, report["summary"])


if __name__ == "__main__":
    main()
