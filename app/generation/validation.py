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


# Any scheme with an authority ("https://", "ftp://", ...) or a "www." host;
# and bare domains followed by a path. Host characters are not limited to
# ASCII: an internationalized host is still a destination a client renders.
LINK = re.compile(
    r"(?:\b[a-z][a-z0-9+.-]*://|\bwww\.)([\w.-]+)|"
    r"(?<![\w.@-])((?:[\w-]+\.)+[^\W\d_]{2,})/\S*",
    re.IGNORECASE,
)
# Schemes that run code or embed content without any host to check.
SCRIPT_SCHEME = re.compile(r"\b(javascript|vbscript|data):", re.IGNORECASE)


def link_hosts(text: str) -> set[str]:
    hosts = {(a or b).lower().rstrip(".,;") for a, b in LINK.findall(text)}
    hosts |= {f"{m.lower()}:" for m in SCRIPT_SCHEME.findall(text)}
    return {h for h in hosts if h}


def untrusted_links(answer: str, trusted_domains: tuple[str, ...]) -> set[str]:
    """Hosts in the answer outside the company's domains. A link in a policy
    answer is an instruction to the employee; a poisoned document must not be
    able to plant one (phishing, exfiltration through image URLs)."""
    trusted = tuple(d.lower() for d in trusted_domains)
    return {
        host
        for host in link_hosts(answer)
        if not any(host == d or host.endswith("." + d) for d in trusted)
    }
