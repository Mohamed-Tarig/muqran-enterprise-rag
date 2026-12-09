import re
import unicodedata

from app.ingestion.parsers.models import ParsedDocument

NORMALIZATION_VERSION = "1.2"

INVISIBLE_CHARACTERS = str.maketrans(
    "",
    "",
    "\ufeff\u200b\u00ad",
)


def fold_arabic_presentation_forms(text: str) -> str:
    """Map Arabic presentation forms (U+FB50-U+FDFF, U+FE70-U+FEFF) to letters.

    PDF text layers often contain contextual glyph forms such as U+FEB3
    instead of U+0633 (SEEN). They look identical but do not match in search
    or embeddings. Only these blocks are NFKC-folded: applying NFKC to the
    whole text would also rewrite superscripts, fractions and full-width forms.
    """
    return "".join(
        _fold_presentation_char(char)
        if 0xFB50 <= ord(char) <= 0xFDFF or 0xFE70 <= ord(char) <= 0xFEFE
        else char
        for char in text
    )


def _fold_presentation_char(char: str) -> str:
    folded = unicodedata.normalize("NFKC", char)
    # Isolated diacritic forms (U+FE70-U+FE7F) decompose to SPACE + mark;
    # the space would split the word, so keep only the combining mark.
    return folded.lstrip(" ") if 0xFE70 <= ord(char) <= 0xFE7F else folded


def normalize_text(text: str) -> str:
    text = fold_arabic_presentation_forms(text)
    text = unicodedata.normalize("NFC", text)

    text = text.replace("\r\n", "\n")
    text = text.replace("\r", "\n")

    text = text.translate(INVISIBLE_CHARACTERS)

    text = re.sub(r"[^\S\n]+", " ", text)

    text = "\n".join(line.strip() for line in text.split("\n"))

    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


def normalize_document(
    document: ParsedDocument,
) -> ParsedDocument:
    normalized = document.model_copy(deep=True)

    for block in normalized.blocks:
        block.section_path = [normalize_text(section) for section in block.section_path]

        if block.block_type == "code":
            continue

        if block.table_rows is not None:
            block.table_rows = [
                [normalize_text(cell) for cell in row] for row in block.table_rows
            ]

            block.text = "\n".join(" | ".join(row) for row in block.table_rows)

        else:
            block.text = normalize_text(block.text)

    return normalized
