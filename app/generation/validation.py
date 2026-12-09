"""Deterministic checks on generated answers (no second LLM needed)."""

import re

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
ARABIC_LETTER = re.compile(r"[؀-ۿ]")
LATIN_LETTER = re.compile(r"[A-Za-z]")
# A number not glued to a Latin letter (so grade "G3" or code "E-403" parts
# like "E" are not misread), with optional thousands separators/decimals.
NUMBER = re.compile(r"(?<![A-Za-z])\d+(?:[,٬]\d{3})*(?:[.٫]\d+)?")


def detect_language(text: str) -> str:
    arabic = len(ARABIC_LETTER.findall(text))
    latin = len(LATIN_LETTER.findall(text))
    return "ar" if arabic >= latin else "en"


def numbers(text: str) -> set[str]:
    """Numbers in canonical form: ASCII digits, no thousands separators."""
    normalized = text.translate(ARABIC_DIGITS)
    found = set()
    for match in NUMBER.findall(normalized):
        value = match.replace(",", "").replace("٬", "").replace("٫", ".")
        found.add(value.lstrip("0") or "0")
    return found


def ungrounded_numbers(
    answer: str, evidence_texts: list[str], question: str
) -> set[str]:
    """Numbers in the answer that appear neither in the cited passages nor in
    the question. A policy answer with an unsupported number is the most
    damaging kind of hallucination (wrong amount, wrong deadline)."""
    allowed = numbers(question)
    for text in evidence_texts:
        allowed |= numbers(text)
    return numbers(answer) - allowed
