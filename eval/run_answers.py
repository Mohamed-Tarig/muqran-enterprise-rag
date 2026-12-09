"""End-to-end evaluation: retrieval + generation + validation.

    uv run python -m eval.run_answers --label qwen3-4b --model qwen3:4b

Phase 1 answers every question with the serving index and the chosen
generation model. Phase 2 grades answerable, non-abstained answers with a
judge model. Phases are separate so the GPU is not swapping models per
question.
"""

import argparse
import json
from dataclasses import asdict
from datetime import UTC, datetime

from app.core.config import settings
from app.generation import AnswerService, OllamaChat
from app.generation.service import INSUFFICIENT
from app.indexing.factory import build_indexer
from app.retrieval import DenseRetriever, PostgresAccessGuard
from app.storage.postgres import engine
from eval.answers.judge import judge
from eval.answers.metrics import evaluate_answer, summarize_answers
from eval.run_retrieval import RESULTS, expected_versions, load_dataset


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--label", required=True)
    parser.add_argument("--model", default=settings.generation_model)
    parser.add_argument("--think", action="store_true")
    parser.add_argument("--judge-model", default=settings.judge_model)
    parser.add_argument("--no-judge", action="store_true")
    parser.add_argument("--top-k", type=int, default=6)
    parser.add_argument("--limit", type=int, help="First N questions (smoke test)")
    args = parser.parse_args()

    indexer = build_indexer(settings)
    retriever = DenseRetriever(
        indexer.embedder, indexer.vector_index, PostgresAccessGuard(engine)
    )
    llm = OllamaChat(args.model, base_url=settings.ollama_url, think=args.think)
    service = AnswerService(retriever, llm, top_k=args.top_k)

    dataset = load_dataset()[: args.limit]
    versions = expected_versions(datetime(2026, 12, 9, 23, 59, tzinfo=UTC))

    service.answer("warm-up", ["all_employees"])
    results = []
    for record in dataset:
        answer = service.answer(record["question"], record["user_groups"])
        results.append(evaluate_answer(record, answer, versions))
        print(f"{record['id']} {answer.status:22} {answer.text[:90]!r}", flush=True)

    if not args.no_judge:
        judge_llm = OllamaChat(args.judge_model, base_url=settings.ollama_url)
        by_id = {r["id"]: r for r in dataset}
        for result in results:
            record = by_id[result.id]
            if not result.answerable or "version_history" in result.requires:
                continue
            if result.status == INSUFFICIENT:
                result.judge = {"verdict": "incorrect", "reason": "abstained"}
                continue
            result.judge = judge(
                judge_llm, record["question"], record["expected_answer"], result.answer
            )

    summary = summarize_answers(results)
    report = {
        "label": args.label,
        "generation_model": args.model,
        "think": args.think,
        "judge_model": None if args.no_judge else args.judge_model,
        "index_generation": indexer.generation.name,
        "top_k": args.top_k,
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "summary": summary,
        "answers": [asdict(r) for r in results],
    }
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"answers_{args.label}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    headline = {k: v for k, v in summary.items() if not isinstance(v, dict)}
    print(json.dumps({"label": args.label, **headline}, indent=2, ensure_ascii=False))
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
