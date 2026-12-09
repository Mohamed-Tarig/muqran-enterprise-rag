"""Compare retrieval runs and test whether differences are real.

    uv run python -m eval.compare_retrieval --baseline A B C ...

Each question is a paired observation (same question, two systems), so the
exact McNemar test applies: only questions where the systems disagree
carry information. Questions that share evidence (the same fact asked in
English and Arabic, or three phrasings of one threshold) are correlated, so
the test is repeated over evidence families. With ~110 scored questions, a
2-3 point difference is usually a handful of questions and not significant.
"""

import argparse
import json
from math import comb
from pathlib import Path

from eval.retrieval.metrics import QuestionResult, is_scored

RESULTS = Path(__file__).parent / "results"
COLUMNS = (
    "hit@1",
    "hit@5",
    "recall@5",
    "mrr@10",
    "distractor_outranks_evidence",
    "leaks",
    "context_chars@5",
    "latency_ms_p50",
)


def mcnemar_p(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value for b vs c discordant pairs."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(comb(n, i) for i in range(min(b, c) + 1)) / 2**n
    return min(1.0, 2 * tail)


def load(label: str) -> dict:
    return json.loads((RESULTS / f"retrieval_{label}.json").read_text(encoding="utf-8"))


def hits(report: dict, k: int) -> dict[str, tuple[str, bool]]:
    """Question id -> (evidence family, hit within k), scored questions only."""
    out = {}
    for q in report["questions"]:
        result = QuestionResult(**q)
        if is_scored(result):
            hit = result.evidence_rank is not None and result.evidence_rank <= k
            out[result.id] = (result.evidence_key, hit)
    return out


def discordant(a: dict, b: dict) -> tuple[int, int]:
    """Questions only A got right, and only B got right."""
    shared = a.keys() & b.keys()
    return (
        sum(a[q][1] and not b[q][1] for q in shared),
        sum(b[q][1] and not a[q][1] for q in shared),
    )


def discordant_families(a: dict, b: dict) -> tuple[int, int]:
    """Same, after collapsing questions that share evidence into one
    observation (their outcomes are correlated, not independent)."""
    families: dict[str, list[tuple[bool, bool]]] = {}
    for q in a.keys() & b.keys():
        families.setdefault(a[q][0], []).append((a[q][1], b[q][1]))
    only_a = only_b = 0
    for outcomes in families.values():
        score_a = sum(x for x, _ in outcomes)
        score_b = sum(y for _, y in outcomes)
        only_a += score_a > score_b
        only_b += score_b > score_a
    return only_a, only_b


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", required=True)
    parser.add_argument("labels", nargs="+")
    args = parser.parse_args()

    base = load(args.baseline)
    base_hits = hits(base, 1)
    print(
        "| run | "
        + " | ".join(COLUMNS)
        + " | hit@1 vs baseline: questions b/c, p | evidence families b/c, p |"
    )
    print("|---|" + "---:|" * (len(COLUMNS) + 2))

    for label in [args.baseline, *args.labels]:
        report = load(label)
        cells = [str(report["summary"].get(c)) for c in COLUMNS]
        if label == args.baseline:
            versus = families = "—"
        else:
            other = hits(report, 1)
            if other.keys() != base_hits.keys():
                raise SystemExit(f"{label}: scored questions differ from baseline")
            x, y = discordant(base_hits, other)
            versus = f"{x}/{y}, p={mcnemar_p(x, y):.3f}"
            x, y = discordant_families(base_hits, other)
            families = f"{x}/{y}, p={mcnemar_p(x, y):.3f}"
        print(f"| {label} | " + " | ".join(cells) + f" | {versus} | {families} |")


if __name__ == "__main__":
    main()
