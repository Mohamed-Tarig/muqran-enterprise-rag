"""PDF parser with layout-aware structure recovery.

PDFs store positioned glyphs, not document structure. This parser recovers:

* headings, from font size relative to the dominant body size;
* tables, via PyMuPDF table detection, kept as structured rows;
* list items, from bullet and numbering markers;
* paragraphs, by joining visually wrapped lines.

It also repairs two extraction artefacts seen in real PDFs:

* hyphens exported as U+00AD (soft hyphen), see ``_repair_soft_hyphens``;
* Arabic text in visual (reversed) order. Table cells are read with clipped
  ``get_text`` to avoid it; ``_restore_logical_order`` is a safety net for
  PDFs whose text layer itself is stored in visual order.

Converting Arabic presentation forms (e.g. U+FEB3) to base letters is done
later by normalization, because it applies to every format.
"""

import re
import unicodedata
from collections import Counter
from itertools import pairwise

import pymupdf

from app.ingestion.parsers.base import DocumentParser
from app.ingestion.parsers.models import (
    DocumentBlock,
    ParsedDocument,
)

HEADING_SIZE_RATIO = 1.08
MAX_HEADING_CHARS = 200

BULLET_PATTERN = re.compile(r"^\s*(?:[•◦▪●\-–]|\d{1,3}[.)])\s+")
SOFT_HYPHEN = "\N{SOFT HYPHEN}"
DETACHED_NUMBER_SUFFIX = re.compile(r"(\d) ([%.])(?=\s|$)")
LTR_RUN = re.compile(r"[0-9A-Za-z٠-٩۰-۹][0-9A-Za-z٠-٩۰-۹.,:%/@\-_]*")


class PDFParser(DocumentParser):
    name = "pymupdf"
    version = "2.1"

    def supports(self, mime_type: str) -> bool:
        return mime_type == "application/pdf"

    def parse(
        self,
        content: bytes,
        mime_type: str,
        language: str | None = None,
    ) -> ParsedDocument:
        with pymupdf.open(stream=content, filetype="pdf") as document:
            if document.needs_pass:
                raise ValueError("Encrypted PDF is not supported")

            page_count = len(document)
            items = self._extract_items(document)

        if not any(item["text"].strip() for item in items):
            raise ValueError("PDF contains no extractable text")

        blocks = self._build_blocks(items)

        return ParsedDocument(
            parser_name=self.name,
            parser_version=self.version,
            mime_type=mime_type,
            language=language,
            page_count=page_count,
            blocks=blocks,
        )

    # -- extraction ---------------------------------------------------------

    def _extract_items(self, document: pymupdf.Document) -> list[dict]:
        """Collect text blocks and tables in reading order, with font sizes."""
        items: list[dict] = []

        for page_index, page in enumerate(document):
            page_number = page_index + 1
            tables = page.find_tables().tables
            table_rects = [pymupdf.Rect(table.bbox) for table in tables]

            for table, rect in zip(tables, table_rects, strict=True):
                rows = [
                    row
                    for row in (
                        [_cell_text(page, cell) for cell in table_row.cells]
                        for table_row in table.rows
                    )
                    if any(row)
                ]
                if rows:
                    items.append(
                        {
                            "kind": "table",
                            "page": page_number,
                            "y": rect.y0,
                            "rows": rows,
                            "text": "\n".join(" | ".join(row) for row in rows),
                            "size": 0.0,
                        }
                    )

            for block in page.get_text("dict", sort=True)["blocks"]:
                if block.get("type") != 0:
                    continue

                rect = pymupdf.Rect(block["bbox"])
                if any(_mostly_inside(rect, table_rect) for table_rect in table_rects):
                    continue

                lines = []
                size = 0.0
                for line in block["lines"]:
                    text = "".join(span["text"] for span in line["spans"])
                    if text.strip():
                        lines.append(text)
                        size = max(size, *(span["size"] for span in line["spans"]))

                if lines:
                    items.append(
                        {
                            "kind": "text",
                            "page": page_number,
                            "y": rect.y0,
                            "lines": lines,
                            "text": " ".join(lines),
                            "size": round(size, 1),
                        }
                    )

        items.sort(key=lambda item: (item["page"], item["y"]))
        return items

    # -- structure ------------------------------------------------------------

    def _build_blocks(self, items: list[dict]) -> list[DocumentBlock]:
        body_size = _dominant_body_size(items)
        heading_sizes = sorted(
            {
                item["size"]
                for item in items
                if item["kind"] == "text"
                and item["size"] >= body_size * HEADING_SIZE_RATIO
            },
            reverse=True,
        )

        blocks: list[DocumentBlock] = []
        section_stack: list[tuple[int, str]] = []

        def add(block_type: str, text: str, page: int, **extra) -> None:
            text = text.strip()
            if not text:
                return
            blocks.append(
                DocumentBlock(
                    block_index=len(blocks),
                    block_type=block_type,
                    text=text,
                    page_number=page,
                    section_path=[title for _, title in section_stack],
                    **extra,
                )
            )

        for item in items:
            if item["kind"] == "table":
                add("table", item["text"], item["page"], table_rows=item["rows"])
                continue

            text = _join_lines(item["lines"])
            is_heading = (
                item["size"] in heading_sizes and len(text) <= MAX_HEADING_CHARS
            )

            if is_heading:
                level = min(heading_sizes.index(item["size"]) + 1, 6)
                while section_stack and section_stack[-1][0] >= level:
                    section_stack.pop()
                section_stack.append((level, text))
                add("heading", text, item["page"], heading_level=level)
                continue

            for block_type, part in _split_list_items(item["lines"]):
                add(block_type, part, item["page"])

        return blocks


# -- helpers -------------------------------------------------------------------


def _mostly_inside(rect: pymupdf.Rect, container: pymupdf.Rect) -> bool:
    """True if at least half of ``rect`` lies inside ``container``."""
    overlap = rect & container
    if overlap.is_empty or rect.is_empty:
        return False
    return overlap.get_area() >= 0.5 * rect.get_area()


def _dominant_body_size(items: list[dict]) -> float:
    """Font size carrying the most characters: the document's body text."""
    sizes: Counter[float] = Counter()
    for item in items:
        if item["kind"] == "text":
            sizes[item["size"]] += len(item["text"])
    return sizes.most_common(1)[0][0] if sizes else 0.0


def _split_list_items(lines: list[str]) -> list[tuple[str, str]]:
    """Split a text block into paragraphs and bullet/numbered list items."""
    parts: list[tuple[str, list[str]]] = []

    for line in map(_repair_line, lines):
        match = BULLET_PATTERN.match(line)
        if match:
            parts.append(("list_item", [line[match.end() :]]))
        elif parts:
            parts[-1][1].append(line)
        else:
            parts.append(("paragraph", [line]))

    return [(kind, _join_lines(part_lines)) for kind, part_lines in parts]


def _repair_line(line: str) -> str:
    """Fix one visual line: hyphen glyphs, visual order, detached suffixes.

    Done per line (not per block) so that reversing a visually ordered line
    never swaps the order of the lines around it.
    """
    line = _restore_logical_order(_repair_soft_hyphens(line))
    # In right-to-left lines, neutral characters after a number ("10%", "1.")
    # are emitted as separate runs and come back as "10 %" or "1 .".
    return DETACHED_NUMBER_SUFFIX.sub(r"\1\2", line)


def _join_lines(lines: list[str]) -> str:
    """Join visually wrapped lines into one logical paragraph."""
    text = ""
    for raw in lines:
        line = _repair_line(raw).strip()
        if not text:
            text = line
        elif text.endswith("\u00ad"):
            # Soft hyphen at a line end: a word hyphenated across the break.
            text = text[:-1] + line
        elif text.endswith("-") and line[:1].islower():
            # Hard hyphen at a line end ("Riyadh-" / "based"): keep it.
            text = text + line
        else:
            text = f"{text} {line}"
    return DETACHED_NUMBER_SUFFIX.sub(r"\1\2", text.removesuffix("\u00ad"))


def _repair_soft_hyphens(text: str) -> str:
    """PDF text layers often map the hyphen glyph to U+00AD (soft hyphen).

    Between two visible characters it is a real hyphen ("HR-POL-001",
    "Riyadh-based"); normalization would otherwise delete it.
    """
    text = re.sub(rf"(?<=\S){SOFT_HYPHEN}(?=\S)", "-", text)
    # A soft hyphen at the end marks a line-break hyphenation: keep it for
    # _join_lines to re-join the word. Drop any other.
    trailing = text.rstrip(" ").endswith(SOFT_HYPHEN)
    text = text.replace(SOFT_HYPHEN, "")
    return text.rstrip(" ") + SOFT_HYPHEN if trailing else text


def _cell_text(page: pymupdf.Page, cell_rect) -> str:
    """Text of one table cell.

    Read with a clipped ``get_text`` rather than ``Table.extract()``: the latter
    returns right-to-left cells in visual order with misplaced diacritics,
    while ``get_text`` applies MuPDF's bidi handling.
    """
    if cell_rect is None:  # merged cell
        return ""
    # No sort=True: it orders spans left-to-right, which reverses Arabic words.
    raw = page.get_text("text", clip=pymupdf.Rect(cell_rect))
    lines = [line for line in raw.split("\n") if line.strip()]
    return _join_lines(lines)


def _presentation_position(char: str) -> str | None:
    """Positional form of an Arabic presentation-form character, if any."""
    code = ord(char)
    if not (0xFB50 <= code <= 0xFDFF or 0xFE70 <= code <= 0xFEFF):
        return None
    name = unicodedata.name(char, "")
    for position in ("INITIAL", "MEDIAL", "FINAL", "ISOLATED"):
        if f"{position} FORM" in name:
            return position
    return None


# In logical order a joining letter (initial/medial) must be followed by a
# letter that joins back (medial/final), and a non-joining one (final/isolated)
# by a letter that starts a new shape (initial/isolated).
_JOINS_FORWARD = {"INITIAL", "MEDIAL"}
_JOINS_BACKWARD = {"MEDIAL", "FINAL"}


def _order_violations(positions: list[str]) -> int:
    return sum(
        (current in _JOINS_FORWARD) != (following in _JOINS_BACKWARD)
        for current, following in pairwise(positions)
    )


def _word_is_reversed(word: str) -> bool | None:
    """True/False if the word's glyph shapes reveal its order, else None.

    Counts letter-joining violations in both directions; the direction with
    fewer violations is the logical one.
    """
    positions = [p for p in map(_presentation_position, word) if p]
    if len(positions) < 2:
        return None

    forward = _order_violations(positions)
    backward = _order_violations(positions[::-1])
    if forward == backward:
        return None
    return backward < forward


def _restore_logical_order(text: str) -> str:
    """Reverse Arabic text that was extracted in visual order.

    Decides by majority vote over words with decisive glyph shapes, then
    reverses the string while keeping Latin and digit runs readable.
    """
    votes = [_word_is_reversed(word) for word in text.split()]
    reversed_votes = votes.count(True)
    if reversed_votes == 0 or reversed_votes <= votes.count(False):
        return text

    flipped = text[::-1]
    return LTR_RUN.sub(lambda match: match.group(0)[::-1], flipped)
