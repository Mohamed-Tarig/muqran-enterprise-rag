import pytest

from app.chunking import ChunkerConfig, RecursiveChunker, StructureAwareChunker
from app.chunking.structure import merge_table_continuations
from app.chunking.text_splitter import split_text
from app.ingestion.parsers.models import DocumentBlock, ParsedDocument


def block(index, block_type, text, path, level=None, page=None):
    return DocumentBlock(
        block_index=index,
        block_type=block_type,
        text=text,
        section_path=list(path),
        heading_level=level,
        page_number=page,
    )


def document(*blocks):
    return ParsedDocument(
        parser_name="test", parser_version="1", mime_type="text/markdown", blocks=blocks
    )


POLICY = ("Leave Policy",)
ENTITLEMENT = ("Leave Policy", "2. Entitlement")
SICK = ("Leave Policy", "3. Sick leave")


def test_chunks_never_mix_large_sections():
    long_text = "Employees accrue leave monthly. " * 10
    doc = document(
        block(0, "heading", "2. Entitlement", ENTITLEMENT, 2),
        block(1, "paragraph", long_text, ENTITLEMENT),
        block(2, "heading", "3. Sick leave", SICK, 2),
        block(3, "paragraph", long_text, SICK),
    )

    chunks = StructureAwareChunker(ChunkerConfig(max_chars=400)).chunk(doc)

    assert [c.section_path for c in chunks] == [ENTITLEMENT, SICK]
    assert chunks[0].text.startswith("2. Entitlement")


def test_small_sibling_sections_are_merged_under_common_parent():
    doc = document(
        block(0, "heading", "2. Entitlement", ENTITLEMENT, 2),
        block(1, "paragraph", "25 days.", ENTITLEMENT),
        block(2, "heading", "3. Sick leave", SICK, 2),
        block(3, "paragraph", "Up to 30 days.", SICK),
    )

    chunks = StructureAwareChunker().chunk(doc)

    assert len(chunks) == 1
    assert chunks[0].section_path == POLICY
    assert "25 days." in chunks[0].text and "Up to 30 days." in chunks[0].text


def test_table_split_by_page_break_is_rejoined_with_row_pages():
    blocks = [
        block(
            0,
            "table",
            "Destination | Allowance\nInside KSA | SAR 450",
            ENTITLEMENT,
            page=1,
        ),
        block(1, "table", "GCC | SAR 650\nWorld | SAR 1,000", ENTITLEMENT, page=2),
    ]

    ((merged, pages),) = merge_table_continuations(blocks)

    assert merged.text.splitlines() == [
        "Destination | Allowance",
        "Inside KSA | SAR 450",
        "GCC | SAR 650",
        "World | SAR 1,000",
    ]
    assert pages == [1, 1, 2, 2]


def test_repeated_header_on_continuation_is_dropped():
    blocks = [
        block(0, "table", "Grade | Days\nG1 | 25", ENTITLEMENT, page=3),
        block(1, "table", "Grade | Days\nG5 | 28", ENTITLEMENT, page=4),
    ]

    ((merged, pages),) = merge_table_continuations(blocks)

    assert merged.text == "Grade | Days\nG1 | 25\nG5 | 28"
    assert pages == [3, 3, 4]


@pytest.mark.parametrize(
    ("first_page", "second_page"),
    [(1, 1), (None, None), (1, 3)],
    ids=["same-page", "no-pages-docx", "not-consecutive"],
)
def test_tables_without_page_break_evidence_stay_separate(first_page, second_page):
    blocks = [
        block(0, "table", "Grade | Days\nG1 | 25", ENTITLEMENT, page=first_page),
        block(1, "table", "Grade | SAR\nG1 | 9,000", ENTITLEMENT, page=second_page),
    ]

    assert len(merge_table_continuations(blocks)) == 2


def test_tables_with_different_columns_stay_separate():
    blocks = [
        block(0, "table", "Grade | Days\nG1 | 25", ENTITLEMENT, page=1),
        block(1, "table", "City | Cap | Notes\nRiyadh | 750 | -", ENTITLEMENT, page=2),
    ]

    assert len(merge_table_continuations(blocks)) == 2


def test_continued_rows_are_cited_to_their_page():
    rows = "\n".join(f"G{i} | {20 + i} days of annual leave" for i in range(12))
    more = "\n".join(f"G{i} | {20 + i} days of annual leave" for i in range(12, 24))
    doc = document(
        block(0, "table", "Grade | Entitlement\n" + rows, ENTITLEMENT, page=1),
        block(1, "table", more, ENTITLEMENT, page=2),
    )

    chunks = StructureAwareChunker(ChunkerConfig(max_chars=300)).chunk(doc)

    assert chunks[0].page_start == chunks[0].page_end == 1
    assert chunks[-1].page_start == chunks[-1].page_end == 2


def test_one_row_table_over_budget_is_kept():
    doc = document(block(0, "table", "Policy | " + "x " * 400, ENTITLEMENT))

    chunks = StructureAwareChunker(ChunkerConfig(max_chars=300)).chunk(doc)

    assert chunks
    assert "".join(c.text for c in chunks).count("x") == 400


def test_oversized_row_is_split_with_header_repeated():
    long_cell = " ".join(f"condition{i}" for i in range(80))
    doc = document(
        block(0, "table", f"Grade | Rule\nG1 | short\nG2 | {long_cell}", ENTITLEMENT)
    )

    chunks = StructureAwareChunker(ChunkerConfig(max_chars=200)).chunk(doc)

    assert all(c.text.startswith("Grade | Rule\n") for c in chunks)
    assert all(len(c.text) <= 200 for c in chunks)
    joined = " ".join(c.text for c in chunks)
    assert "condition0" in joined and "condition79" in joined


def test_large_table_is_split_by_rows_with_header_repeated():
    rows = "\n".join(f"G{i} | {20 + i} days of annual leave" for i in range(40))
    doc = document(block(0, "table", "Grade | Entitlement\n" + rows, ENTITLEMENT))

    chunks = StructureAwareChunker(ChunkerConfig(max_chars=300)).chunk(doc)

    assert len(chunks) > 1
    for chunk in chunks:
        assert chunk.text.startswith("Grade | Entitlement\n")
        assert len(chunk.text) <= 300
    body_rows = [line for c in chunks for line in c.text.splitlines()[1:]]
    assert body_rows == rows.splitlines()


def test_long_paragraph_is_split_at_sentences_within_limit():
    sentences = [f"Rule number {i} applies to every employee." for i in range(30)]
    doc = document(block(0, "paragraph", " ".join(sentences), ENTITLEMENT))

    chunks = StructureAwareChunker(ChunkerConfig(max_chars=250)).chunk(doc)

    assert all(len(c.text) <= 250 for c in chunks)
    assert all(c.text.rstrip().endswith(".") for c in chunks)


def test_chunk_records_pages_and_block_types():
    doc = document(
        block(0, "heading", "2. Entitlement", ENTITLEMENT, 2, page=1),
        block(1, "table", "Grade | Days\nG1 | 25", ENTITLEMENT, page=2),
    )

    (chunk,) = StructureAwareChunker().chunk(doc)

    assert chunk.block_types == ("heading", "table")
    assert (chunk.page_start, chunk.page_end) == (1, 2)


def test_recursive_chunker_respects_size_and_overlap():
    text = " ".join(f"word{i}" for i in range(600))
    doc = document(block(0, "paragraph", text, ENTITLEMENT))

    chunks = RecursiveChunker(ChunkerConfig(max_chars=500, overlap_chars=100)).chunk(
        doc
    )

    assert len(chunks) > 1
    assert all(len(c.text) <= 500 for c in chunks)
    first_tail = chunks[0].text.split()[-3:]
    assert " ".join(first_tail) in chunks[1].text  # overlap carried forward
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


def test_split_text_handles_text_without_separators():
    assert split_text("x" * 25, max_chars=10) == ["x" * 10, "x" * 10, "x" * 5]


@pytest.mark.parametrize("overlap", [-1, 10])
def test_split_text_rejects_invalid_overlap(overlap):
    with pytest.raises(ValueError):
        split_text("abc", max_chars=10, overlap_chars=overlap)


def test_chunking_is_deterministic():
    doc = document(
        block(0, "heading", "2. Entitlement", ENTITLEMENT, 2),
        block(1, "paragraph", "Employees accrue leave. " * 30, ENTITLEMENT),
    )
    chunker = StructureAwareChunker(ChunkerConfig(max_chars=300))

    assert chunker.chunk(doc) == chunker.chunk(doc)
