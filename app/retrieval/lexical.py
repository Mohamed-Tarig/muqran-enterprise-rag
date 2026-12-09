"""Lexical (BM25) encoding for Arabic and English, as Qdrant sparse vectors.

Dense embeddings match meaning; they are weak at exact strings: document IDs
(``OPS-POL-002``), grades (``G5``), amounts (``80,000``) and rare terms. BM25
matches those exactly. Qdrant computes the IDF part server-side
(``Modifier.IDF``), so a document's sparse vector only holds the
term-frequency part, and a query's vector holds a 1 for each distinct term.

Arabic needs normalization before any lexical match: the same word is written
with or without diacritics, with different alef forms, and with attached
prefixes ("والإجازة" = "and the leave").
"""

import hashlib
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

# Version of the tokenizer, hashing and BM25 constants. Any change alters
# the sparse coordinates or weights, so it is part of the index generation
# name: points built by another version are re-indexed, never mixed.
LEXICAL_VERSION = "2"

# BM25 parameters. ``AVG_LENGTH`` is the mean number of terms in an indexed
# chunk, measured when this version was pinned (``python -m
# eval.lexical_stats``: 74.6 over 144 chunks, December 2026). It is fixed
# rather than recomputed per build, so a document's weights do not change
# when other documents are added; a new measurement means a new
# LEXICAL_VERSION.
K1 = 1.2
B = 0.75
AVG_LENGTH = 75.0

_DIACRITICS = re.compile("[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_ALEF = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه"})
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
# Thousands separators inside numbers: "80,000", "80٬000" and "80,000SAR".
_THOUSANDS = re.compile(r"(?<=\d)[,٬](?=\d{3}(?!\d))")
# Hyphen look-alikes (non-breaking hyphen, en dash, minus...) in identifiers.
_DASHES = re.compile("[\u2010-\u2015\u2212\ufe63\uff0d]")
# Identifiers keep their hyphens ("hr-pol-002"); decimals stay one number
# ("1.25"); otherwise words are runs of letters or digits.
_TOKEN = re.compile(r"[a-z]+(?:-[a-z0-9]+)+|\d+(?:\.\d+)?|\w+")

_AR_PREFIXES = ("وبال", "وال", "بال", "كال", "فال", "لل", "ال")
_AR_CONJUNCTIONS = ("و", "ف")
_AR_SUFFIXES = ("ات", "ون", "ين", "ها", "ه")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = _DIACRITICS.sub("", text).translate(_ALEF).translate(_DIGITS)
    text = _DASHES.sub("-", text).replace("٫", ".")
    return _THOUSANDS.sub("", text)


_STOPWORD_TEXT = """
    a an the of to in on for and or is are was be by with at as it this that
    what which who whom how when where do does i my me we our you your can
    من في على إلى الى عن ما ماذا هل هو هي هذا هذه ذلك التي الذي أو او و كم كيف
    متى أين لي أنا نحن مع ثم قد كان يكون عند
"""
STOPWORDS = frozenset(normalize(word) for word in _STOPWORD_TEXT.split())


def _stem_arabic(token: str) -> str:
    for prefix in _AR_PREFIXES:
        if token.startswith(prefix) and len(token) - len(prefix) >= 3:
            token = token[len(prefix) :]
            break
    for suffix in _AR_SUFFIXES:
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            return token[: -len(suffix)]
    return token


def _stem_english(token: str) -> str:
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _arabic_terms(word: str) -> list[str]:
    """The normalized surface form, plus conservative stems as extra terms.

    Keeping the surface form means stemming can only add matches, never
    erase a distinction ("مدينة" city and "مدين" debtor share a stem, but
    their surface forms still differ). A leading conjunction ("وإجازة",
    "and leave") is tried as a separate stem, since it cannot be told apart
    from a root letter by rule alone.
    """
    terms = {word, _stem_arabic(word)}
    if word.startswith(_AR_CONJUNCTIONS) and len(word) >= 5:
        terms.add(_stem_arabic(word[1:]))
    return sorted(t for t in terms if t not in STOPWORDS)


def tokenize(text: str) -> list[str]:
    """Normalized terms. An identifier yields itself and its parts, so
    "HR-POL-002" matches both the exact ID and a question about "POL-002"."""
    terms = []
    for raw in _TOKEN.findall(normalize(text)):
        if "-" in raw:
            terms.append(raw)
            terms.extend(p for p in raw.split("-") if p not in STOPWORDS)
            continue
        if raw in STOPWORDS or raw == "_":
            continue
        if raw.isascii():
            terms.append(_stem_english(raw) if raw.isalpha() else raw)
        else:
            terms.extend(_arabic_terms(raw))
    return terms


def term_index(term: str) -> int:
    """Stable 32-bit index for a term (Python's ``hash`` is salted per
    process, so it cannot be used for an index that outlives the process)."""
    return int.from_bytes(hashlib.blake2b(term.encode(), digest_size=4).digest(), "big")


@dataclass(frozen=True)
class SparseVector:
    indices: list[int]
    values: list[float]


def _sparse(weights: dict[int, float]) -> SparseVector:
    items = sorted(weights.items())
    return SparseVector([i for i, _ in items], [v for _, v in items])


def encode_document(text: str) -> SparseVector:
    """BM25 term-frequency part; Qdrant multiplies by IDF at query time."""
    terms = tokenize(text)
    length = len(terms)
    weights: dict[int, float] = {}
    for term, tf in Counter(terms).items():
        score = tf * (K1 + 1) / (tf + K1 * (1 - B + B * length / AVG_LENGTH))
        index = term_index(term)
        weights[index] = weights.get(index, 0.0) + score
    return _sparse(weights)


def encode_query(text: str) -> SparseVector:
    return _sparse({term_index(t): 1.0 for t in set(tokenize(text))})
