from app.ingestion.normalization import (
    normalize_document,
    normalize_text,
)
from app.ingestion.parsers.models import (
    DocumentBlock,
    ParsedDocument,
)


def test_normalize_excessive_whitespace():
    assert normalize_text("  Annual   leave:   21 days  ") == "Annual leave: 21 days"


def test_normalize_line_endings():
    assert normalize_text("First\r\n\r\n\r\nSecond\rThird") == "First\n\nSecond\nThird"


def test_remove_invisible_characters():
    assert (
        normalize_text("\ufeffMuqran\u200b Technologies\u00ad") == "Muqran Technologies"
    )


def test_unicode_nfc_normalization():
    assert normalize_text("Cafe\u0301") == "Café"


def test_arabic_letters_preserved():
    text = "إدارة الموارد البشرية والأمن"

    assert normalize_text(text) == text


def test_arabic_diacritics_preserved():
    text = "يستحق الموظف ٢١ يوماً"

    assert normalize_text(text) == text


def test_numbers_preserved():
    text = "Approval limit: 5000 SAR — ٥٠٠٠ ريال"

    assert normalize_text(text) == text


def test_normalization_is_idempotent():
    text = "  Muqran   Technologies\r\n\r\n\r\nPolicy "

    normalized = normalize_text(text)

    assert normalize_text(normalized) == normalized


def test_empty_text_normalization():
    assert normalize_text("") == ""
    assert normalize_text(" \t\n ") == ""


def create_parsed_document(blocks):
    return ParsedDocument(
        parser_name="test-parser",
        parser_version="1.0",
        mime_type="text/markdown",
        language="ar",
        blocks=blocks,
    )


def test_normalize_document_preserves_original():
    document = create_parsed_document(
        [
            DocumentBlock(
                block_index=0,
                block_type="paragraph",
                text="Annual   leave",
            )
        ]
    )

    normalized = normalize_document(document)

    assert document.blocks[0].text == "Annual   leave"
    assert normalized.blocks[0].text == "Annual leave"


def test_code_block_formatting_preserved():
    code = "def example():\n    return True"

    document = create_parsed_document(
        [
            DocumentBlock(
                block_index=0,
                block_type="code",
                text=code,
            )
        ]
    )

    normalized = normalize_document(document)

    assert normalized.blocks[0].text == code


def test_table_structure_preserved():
    document = create_parsed_document(
        [
            DocumentBlock(
                block_index=0,
                block_type="table",
                text="Original table",
                table_rows=[
                    ["Role", "Approval   Limit"],
                    ["Manager", "5000   SAR"],
                ],
            )
        ]
    )

    normalized = normalize_document(document)
    table = normalized.blocks[0]

    assert table.table_rows == [
        ["Role", "Approval Limit"],
        ["Manager", "5000 SAR"],
    ]

    assert table.text == ("Role | Approval Limit\nManager | 5000 SAR")


def test_section_path_normalization():
    document = create_parsed_document(
        [
            DocumentBlock(
                block_index=0,
                block_type="paragraph",
                text="Policy content",
                section_path=[
                    "HR   Policy",
                    "Annual   Leave",
                ],
            )
        ]
    )

    normalized = normalize_document(document)

    assert normalized.blocks[0].section_path == [
        "HR Policy",
        "Annual Leave",
    ]


def test_block_metadata_preserved():
    document = create_parsed_document(
        [
            DocumentBlock(
                block_index=0,
                block_type="heading",
                text="Leave   Policy",
                heading_level=2,
                page_number=3,
            )
        ]
    )

    normalized = normalize_document(document)
    block = normalized.blocks[0]

    assert block.block_index == 0
    assert block.block_type == "heading"
    assert block.heading_level == 2
    assert block.page_number == 3
    assert block.text == "Leave Policy"
    assert normalized.language == "ar"
    assert normalized.parser_version == "1.0"


def test_folds_arabic_presentation_forms():
    from app.ingestion.normalization import normalize_text

    # "سياسة" written with contextual glyph forms, as PDF text layers produce.
    assert normalize_text("ﺳﻴﺎﺳﺔ") == "سياسة"
    # Lam-alef ligature expands to two letters.
    assert normalize_text("ﻻ") == "لا"


def test_presentation_form_folding_does_not_touch_other_compatibility_chars():
    from app.ingestion.normalization import normalize_text

    # Full NFKC would turn these into "2" and "fi"; meaning must be preserved.
    assert normalize_text("m²") == "m²"
    assert normalize_text("ﬁle") == "ﬁle"


def test_isolated_diacritic_forms_do_not_split_words():
    from app.ingestion.normalization import normalize_text

    # U+FE76 is ARABIC FATHA ISOLATED FORM; NFKC alone gives " َ".
    assert normalize_text("بﹶت") == "بَت"
