"""LLM-as-judge for answer correctness against the reference answer.

Used only where deterministic checks cannot decide (wording, yes/no, names).
A judge is itself a model with errors and biases (it may favour answers in
its own style), so its agreement with a human is measured on a sample and
reported next to the scores (see docs/GENERATION.md).
"""

from app.generation.llm import ChatModel

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "reason": {"type": "string"},
        "verdict": {
            "type": "string",
            "enum": ["correct", "partially_correct", "incorrect"],
        },
    },
    "required": ["reason", "verdict"],
}

JUDGE_PROMPT = """You grade answers from a company knowledge assistant.
Compare the CANDIDATE answer with the REFERENCE answer for the QUESTION.

- "correct": the candidate states the same essential facts as the reference
  (numbers, names, conditions that change the outcome) and contradicts none
  of them. Extra correct detail, different wording or a different language
  are fine.
- "partially_correct": some essential facts are right but one is missing,
  or the candidate mixes the right fact with a wrong one.
- "incorrect": the essential fact is wrong or missing, or the candidate
  refuses to answer.
If the reference reports a conflict between two sources, the candidate must
mention both sides to be correct.
First write a one-sentence reason, then the verdict."""


def judge(llm: ChatModel, question: str, reference: str, candidate: str) -> dict:
    completion = llm.complete_json(
        [
            {"role": "system", "content": JUDGE_PROMPT},
            {
                "role": "user",
                "content": (
                    f"QUESTION: {question}\n\nREFERENCE: {reference}\n\n"
                    f"CANDIDATE: {candidate}"
                ),
            },
        ],
        JUDGE_SCHEMA,
    )
    return {
        "verdict": completion.data.get("verdict", "incorrect"),
        "reason": completion.data.get("reason", ""),
        "model": completion.model,
    }
