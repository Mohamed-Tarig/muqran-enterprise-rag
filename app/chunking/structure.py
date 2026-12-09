"""Structure-aware chunking over parsed document blocks.

Rules, in order:

1. Tables split by a page break are merged back into one table (adjacent
   blocks on consecutive pages, same section, same column count); a
   repeated header row is dropped. Each row keeps its own page number.
2. Blocks are grouped by section (heading path). A chunk never mixes
   sections, except that a too-small chunk is merged into a sibling.
3. Tables are kept whole when they fit; otherwise they are split by rows and
   every slice repeats the header row, so no row loses its column meaning.
4. Paragraphs longer than the limit are split at sentence boundaries.
"""

from app.chunking.models import Chunk, ChunkerConfig, _Piece
from app.chunking.text_splitter import split_text
from app.ingestion.parsers.models import DocumentBlock, ParsedDocument

CELL_SEPARATOR = " | "


class StructureAwareChunker:
    name = "structure"
    version = "1.0"

    def __init__(self, config: ChunkerConfig | None = None):
        self.config = config or ChunkerConfig()

    def chunk(self, document: ParsedDocument) -> list[Chunk]:
        merged = merge_table_continuations(
            [block for block in document.blocks if block.text.strip()]
        )
        row_pages = {id(block): pages for block, pages in merged}
        blocks = [block for block, _ in merged]

        groups: list[list[_Piece]] = []
        for section_blocks in _group_by_section(blocks):
            pieces = [
                piece
                for block in section_blocks
                for piece in self._pieces(block, row_pages[id(block)])
            ]
            groups.extend(self._pack(pieces))

        groups = self._merge_small(groups)

        return [_to_chunk(index, group) for index, group in enumerate(groups)]

    def _pieces(
        self, block: DocumentBlock, row_pages: list[int | None]
    ) -> list[_Piece]:
        path = tuple(block.section_path)
        pages = [block.page_number] if block.page_number else []
        text = block.text.strip()

        if block.block_type == "table":
            return [
                _Piece(part, "table", path, part_pages)
                for part, part_pages in _split_table(
                    text, self.config.max_chars, row_pages
                )
            ]

        if len(text) <= self.config.max_chars:
            return [_Piece(text, block.block_type, path, pages)]

        return [
            _Piece(part, block.block_type, path, pages)
            for part in split_text(text, self.config.max_chars)
        ]

    def _pack(self, pieces: list[_Piece]) -> list[list[_Piece]]:
        groups: list[list[_Piece]] = []
        current: list[_Piece] = []

        for piece in pieces:
            if current and _length([*current, piece]) > self.config.max_chars:
                groups.append(current)
                current = []
            current.append(piece)

        if current:
            groups.append(current)

        return groups

    def _merge_small(self, groups: list[list[_Piece]]) -> list[list[_Piece]]:
        """Merge chunks below ``min_chars`` into a neighbour that shares a
        parent section, when the result still fits."""
        merged: list[list[_Piece]] = []

        for group in groups:
            if merged and self._can_merge(merged[-1], group):
                merged[-1] = merged[-1] + group
            else:
                merged.append(group)

        return merged

    def _can_merge(self, previous: list[_Piece], following: list[_Piece]) -> bool:
        small = (
            _length(previous) < self.config.min_chars
            or _length(following) < self.config.min_chars
        )
        if not small:
            return False

        if _length(previous + following) > self.config.max_chars:
            return False

        return len(_common_prefix(_path(previous), _path(following))) >= 1


def merge_table_continuations(
    blocks: list[DocumentBlock],
) -> list[tuple[DocumentBlock, list[int | None]]]:
    """Re-join a table that a page break split into separate table blocks.

    Returns each block with the page of every line of its text (for a table:
    header plus rows), so a continued row is still cited to its own page.
    Merging requires evidence of a page break: both blocks carry page
    numbers and the second starts on the next page. Two different tables
    with the same column count on one page (or in a DOCX) stay separate.
    """
    result: list[tuple[DocumentBlock, list[int | None]]] = []

    for block in blocks:
        lines = block.text.splitlines()
        pages = [block.page_number] * len(lines)
        previous, previous_pages = result[-1] if result else (None, [])

        if (
            previous is not None
            and previous.block_type == "table"
            and block.block_type == "table"
            and previous.section_path == block.section_path
            and previous_pages[-1] is not None
            and block.page_number == previous_pages[-1] + 1
            and _column_count(previous.text) == _column_count(block.text)
        ):
            previous_lines = previous.text.splitlines()
            if lines and lines[0] == previous_lines[0]:
                lines, pages = lines[1:], pages[1:]  # header repeated on new page
            merged = previous.model_copy(
                update={"text": "\n".join(previous_lines + lines)}
            )
            result[-1] = (merged, previous_pages + pages)
            continue

        result.append((block, pages))

    return result


def _split_table(
    text: str, max_chars: int, row_pages: list[int | None]
) -> list[tuple[str, list[int]]]:
    """Split a table into slices of whole rows, each starting with the
    header. A row longer than the limit is itself split, header repeated."""
    lines = text.splitlines()
    pages = row_pages if len(row_pages) == len(lines) else [None] * len(lines)

    if len(text) <= max_chars or len(lines) < 2:
        if len(text) <= max_chars:
            return [(text, _pages(pages))]
        return [(part, _pages(pages)) for part in split_text(text, max_chars)]

    header, rows, row_pages = lines[0], lines[1:], pages[1:]
    slices: list[tuple[str, list[int]]] = []
    current: list[str] = []
    current_pages: list[int | None] = []

    def flush():
        if current:
            slices.append(("\n".join([header, *current]), _pages(current_pages)))
            current.clear()
            current_pages.clear()

    for row, page in zip(rows, row_pages, strict=True):
        if len(header) + 1 + len(row) > max_chars:
            flush()
            budget = max(1, max_chars - len(header) - 1)
            for part in split_text(row, budget):
                slices.append((f"{header}\n{part}", _pages([page])))
            continue
        if current and len("\n".join([header, *current, row])) > max_chars:
            flush()
        current.append(row)
        current_pages.append(page)

    flush()
    return slices


def _pages(pages: list[int | None]) -> list[int]:
    return sorted({p for p in pages if p is not None})


def _group_by_section(blocks: list[DocumentBlock]) -> list[list[DocumentBlock]]:
    groups: list[list[DocumentBlock]] = []

    for block in blocks:
        if groups and groups[-1][-1].section_path == block.section_path:
            groups[-1].append(block)
        else:
            groups.append([block])

    return groups


def _column_count(table_text: str) -> int:
    first_row = table_text.splitlines()[0] if table_text else ""
    return first_row.count(CELL_SEPARATOR) + 1


def _length(pieces: list[_Piece]) -> int:
    return len("\n".join(piece.text for piece in pieces))


def _path(pieces: list[_Piece]) -> tuple[str, ...]:
    path = pieces[0].section_path
    for piece in pieces[1:]:
        path = _common_prefix(path, piece.section_path)
    return path


def _common_prefix(a: tuple[str, ...], b: tuple[str, ...]) -> tuple[str, ...]:
    prefix = []
    for left, right in zip(a, b, strict=False):
        if left != right:
            break
        prefix.append(left)
    return tuple(prefix)


def _to_chunk(index: int, pieces: list[_Piece]) -> Chunk:
    pages = [page for piece in pieces for page in piece.pages]
    block_types = tuple(dict.fromkeys(piece.block_type for piece in pieces))

    return Chunk(
        chunk_index=index,
        text="\n".join(piece.text for piece in pieces),
        section_path=_path(pieces),
        block_types=block_types,
        page_start=min(pages) if pages else None,
        page_end=max(pages) if pages else None,
    )
