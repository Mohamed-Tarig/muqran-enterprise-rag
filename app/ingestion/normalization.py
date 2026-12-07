import re
import unicodedata

from app.ingestion.parsers.models import ParsedDocument

NORMALIZATION_VERSION = "1.0"

INVISIBLE_CHARACTERS = str.maketrans(
    "",
    "",
    "\ufeff\u200b\u00ad",
)


def normalize_text(text: str) -> str:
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
