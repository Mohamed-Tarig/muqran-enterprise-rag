"""PDF parser 2.0: structure recovery and extraction repairs.

The PDFs here are rendered from Markdown by the corpus builder, so they have
real fonts, layout and Arabic shaping, unlike hand-built test PDFs.
"""

import pytest

from app.ingestion.normalization import fold_arabic_presentation_forms
from app.ingestion.parsers.pdf import (
    PDFParser,
    _repair_soft_hyphens,
    _restore_logical_order,
    _word_is_reversed,
)
from app.ingestion.processing import DocumentProcessor, create_parser_registry

build_corpus = pytest.importorskip("scripts.build_corpus")

try:
    build_corpus._font_archive()
except FileNotFoundError:
    pytest.skip("PDF rendering font not available", allow_module_level=True)


@pytest.fixture(scope="module")
def processor():
    return DocumentProcessor(create_parser_registry())


ENGLISH_DOC = """# Travel Policy

Policy ID: OPS-POL-001. Riyadh-based staff only.

## Allowances

Daily allowances depend on the destination.

| Destination | Allowance |
|---|---|
| Inside Saudi Arabia | SAR 450 |
| GCC countries | SAR 650 |

## Booking

- Book through the Travel Desk.
- Submit requests 7 working days ahead.
"""

ARABIC_DOC = """# سياسة السفر

## البدل اليومي

يستحق الموظف بدلاً يومياً حسب الوجهة.

| الوجهة | البدل |
|---|---|
| داخل المملكة | 450 ريالاً |
| دول الخليج | 650 ريالاً |
"""


def parse(processor, markdown, language):
    content = build_corpus.render_pdf(markdown, language)
    return processor.process(content, "application/pdf", language)


def test_recovers_heading_hierarchy(processor):
    document = parse(processor, ENGLISH_DOC, "en")
    headings = [
        (b.heading_level, b.text) for b in document.blocks if b.block_type == "heading"
    ]

    assert headings == [(1, "Travel Policy"), (2, "Allowances"), (2, "Booking")]


def test_assigns_section_paths(processor):
    document = parse(processor, ENGLISH_DOC, "en")
    paragraph = next(b for b in document.blocks if b.text.startswith("Daily"))

    assert paragraph.section_path == ["Travel Policy", "Allowances"]


def test_extracts_tables_as_rows(processor):
    document = parse(processor, ENGLISH_DOC, "en")
    table = next(b for b in document.blocks if b.block_type == "table")

    assert table.table_rows[0] == ["Destination", "Allowance"]
    assert ["GCC countries", "SAR 650"] in table.table_rows


def test_detects_list_items(processor):
    document = parse(processor, ENGLISH_DOC, "en")
    items = [b.text for b in document.blocks if b.block_type == "list_item"]

    assert items == [
        "Book through the Travel Desk.",
        "Submit requests 7 working days ahead.",
    ]


def test_keeps_hyphens_exported_as_soft_hyphens(processor):
    document = parse(processor, ENGLISH_DOC, "en")
    text = " ".join(b.text for b in document.blocks)

    assert "OPS-POL-001" in text
    assert "Riyadh-based" in text


def test_arabic_pdf_yields_base_letters_not_presentation_forms(processor):
    document = parse(processor, ARABIC_DOC, "ar")
    text = " ".join(b.text for b in document.blocks)

    assert "سياسة السفر" in text
    assert not any(0xFB50 <= ord(c) <= 0xFEFE for c in text)


def test_arabic_table_cells_are_in_logical_order(processor):
    document = parse(processor, ARABIC_DOC, "ar")
    table = next(b for b in document.blocks if b.block_type == "table")

    assert table.table_rows[0] == ["الوجهة", "البدل"]
    assert ["دول الخليج", "650 ريالاً"] in table.table_rows


def test_scanned_pdf_has_no_text_layer():
    content = build_corpus.render_scanned_pdf(ARABIC_DOC, "ar")

    with pytest.raises(ValueError, match="no extractable text"):
        PDFParser().parse(content, "application/pdf", "ar")


# --- unit tests for the repair helpers --------------------------------------


def test_soft_hyphen_between_characters_becomes_hyphen():
    assert (
        _repair_soft_hyphens("HR\N{SOFT HYPHEN}POL\N{SOFT HYPHEN}001") == "HR-POL-001"
    )


def test_dangling_soft_hyphen_is_removed():
    from app.ingestion.parsers.pdf import _join_lines

    assert _join_lines(["the end\N{SOFT HYPHEN} "]) == "the end"


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("ﺍﻟﻤﺮﺣﻠﺔ", False),  # المرحلة, logical order
        ("ﺔﻠﺣﺮﻤﻟﺍ", True),  # same word, visual order
        ("ﻝﻭﺆﺴﻤﻟﺍ", True),  # starts and ends with isolated forms
        ("ﺍ", None),  # one letter: undecidable
        ("Travel", None),  # no presentation forms
    ],
)
def test_word_order_detection(word, expected):
    assert _word_is_reversed(word) is expected


def test_restores_reversed_text_and_keeps_numbers():
    visual = "2026 ﻞﻳﺮﺑﺃ 10"

    assert fold_arabic_presentation_forms(_restore_logical_order(visual)) == (
        "10 أبريل 2026"
    )


def test_logical_text_is_left_untouched():
    logical = "ﺍﻟﻤﺮﺣﻠﺔ ﺍﻷﻭﻟﻰ"

    assert _restore_logical_order(logical) == logical


def test_rejoins_number_suffixes_split_by_bidi(processor):
    document = parse(
        processor, "# نسبة\n\nلا تتجاوز 10% من الموظفين.\n\n## 1. الغرض\n\nنص.\n", "ar"
    )
    text = " ".join(b.text for b in document.blocks)

    assert "10% من الموظفين" in text
    assert "1. الغرض" in text


def test_detects_third_level_headings(processor):
    markdown = "# Policy\n\n## Section\n\n### Subsection\n\nBody text here.\n"
    document = parse(processor, markdown, "en")
    paragraph = next(b for b in document.blocks if b.text == "Body text here.")

    assert paragraph.section_path == ["Policy", "Section", "Subsection"]


def test_restores_order_per_line_not_per_block():
    from app.ingestion.parsers.pdf import _join_lines

    # Two visually ordered lines: each is reversed, their order is kept.
    first, second = "ﻝﻭﺄﻟﺍ ﺮﻄﺴﻟﺍ", "ﻲﻧﺎﺜﻟﺍ ﺮﻄﺴﻟﺍ"
    joined = fold_arabic_presentation_forms(_join_lines([first, second]))

    assert joined == "السطر الأول السطر الثاني"


def test_arabic_indic_digits_keep_their_order():
    visual = "١٢ ﺔﻠﺣﺮﻤﻟﺍ"

    assert fold_arabic_presentation_forms(_restore_logical_order(visual)) == (
        "المرحلة ١٢"
    )


def test_hard_hyphen_at_line_end_is_kept():
    from app.ingestion.parsers.pdf import _join_lines

    assert _join_lines(["Riyadh-", "based staff"]) == "Riyadh-based staff"
    assert _join_lines(["docu\N{SOFT HYPHEN}", "ment"]) == "document"


def test_three_digit_list_numbers():
    from app.ingestion.parsers.pdf import _split_list_items

    items = _split_list_items(["99. first", "100. second"])

    assert items == [("list_item", "first"), ("list_item", "second")]


def test_text_partly_overlapping_a_table_is_kept():
    import pymupdf

    from app.ingestion.parsers.pdf import _mostly_inside

    table = pymupdf.Rect(0, 100, 500, 300)

    assert _mostly_inside(pymupdf.Rect(10, 120, 200, 140), table)
    assert not _mostly_inside(pymupdf.Rect(10, 80, 200, 104), table)
