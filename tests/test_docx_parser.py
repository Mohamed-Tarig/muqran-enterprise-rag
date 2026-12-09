from io import BytesIO

import pytest
from docx import Document

from app.ingestion.parsers.docx import (
    DOCX_MIME_TYPE,
    DOCXParser,
)


@pytest.fixture
def parser():
    return DOCXParser()


def to_bytes(document):
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def test_docx_supported_mime_type(parser):
    assert parser.supports(DOCX_MIME_TYPE)
    assert not parser.supports("application/pdf")


def test_docx_headings_and_paragraphs(parser):
    document = Document()
    document.add_heading("Leave Policy", level=1)
    document.add_paragraph("Annual leave: 21 days")

    parsed = parser.parse(to_bytes(document), DOCX_MIME_TYPE, "en")

    assert parsed.parser_name == "python-docx"
    assert parsed.language == "en"
    assert len(parsed.blocks) == 2
    assert parsed.blocks[0].block_type == "heading"
    assert parsed.blocks[0].heading_level == 1
    assert parsed.blocks[1].block_type == "paragraph"


def test_docx_section_hierarchy(parser):
    document = Document()
    document.add_heading("HR Policy", level=1)
    document.add_heading("Leave", level=2)
    document.add_paragraph("Annual leave")
    document.add_heading("Benefits", level=2)
    document.add_paragraph("Health insurance")

    parsed = parser.parse(to_bytes(document), DOCX_MIME_TYPE)

    assert parsed.blocks[2].section_path == ["HR Policy", "Leave"]

    assert parsed.blocks[4].section_path == ["HR Policy", "Benefits"]


def test_docx_table_extraction(parser):
    document = Document()
    table = document.add_table(rows=2, cols=2)

    table.cell(0, 0).text = "Role"
    table.cell(0, 1).text = "Limit"
    table.cell(1, 0).text = "Manager"
    table.cell(1, 1).text = "5000 SAR"

    parsed = parser.parse(to_bytes(document), DOCX_MIME_TYPE)

    block = parsed.blocks[0]

    assert block.block_type == "table"
    assert block.table_rows == [
        ["Role", "Limit"],
        ["Manager", "5000 SAR"],
    ]


def test_docx_block_order(parser):
    document = Document()
    document.add_paragraph("Before table")

    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "Table content"

    document.add_paragraph("After table")

    parsed = parser.parse(to_bytes(document), DOCX_MIME_TYPE)

    assert [b.block_type for b in parsed.blocks] == ["paragraph", "table", "paragraph"]

    assert [b.block_index for b in parsed.blocks] == [0, 1, 2]


def test_docx_list_detection(parser):
    document = Document()

    document.add_paragraph("Laptop", style="List Bullet")
    document.add_paragraph("VPN access", style="List Bullet")

    parsed = parser.parse(to_bytes(document), DOCX_MIME_TYPE)

    assert len(parsed.blocks) == 2

    assert all(b.block_type == "list_item" for b in parsed.blocks)


def test_docx_arabic_content(parser):
    document = Document()
    document.add_heading("سياسة الإجازات", level=1)
    document.add_paragraph("يستحق الموظف 21 يوماً من الإجازة السنوية.")

    parsed = parser.parse(to_bytes(document), DOCX_MIME_TYPE, "ar")

    assert parsed.language == "ar"
    assert parsed.blocks[0].text == "سياسة الإجازات"
    assert "21 يوماً" in parsed.blocks[1].text


def test_empty_docx_document(parser):
    parsed = parser.parse(to_bytes(Document()), DOCX_MIME_TYPE)

    assert parsed.blocks == []
    assert parsed.page_count is None
