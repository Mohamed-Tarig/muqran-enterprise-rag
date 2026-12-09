import pytest

from app.ingestion.parsers.markdown import MarkdownParser


@pytest.fixture
def parser():
    return MarkdownParser()


def test_markdown_parser_supports_mime_types(parser):
    assert parser.supports("text/markdown")
    assert parser.supports("text/x-markdown")
    assert not parser.supports("application/pdf")


def test_parse_headings_and_paragraphs(parser):
    content = b"# Leave Policy\n\nEmployees receive 21 days."

    parsed = parser.parse(content, "text/markdown", "en")

    assert len(parsed.blocks) == 2
    assert parsed.language == "en"
    assert parsed.blocks[0].block_type == "heading"
    assert parsed.blocks[0].heading_level == 1
    assert parsed.blocks[1].block_type == "paragraph"
    assert parsed.blocks[1].text == "Employees receive 21 days."


def test_section_hierarchy(parser):
    content = b"""# HR Policy

## Leave

Annual leave.

### Eligibility

Full-time employees.

## Benefits

Health insurance.
"""

    parsed = parser.parse(content, "text/markdown")

    paragraphs = [block for block in parsed.blocks if block.block_type == "paragraph"]

    assert paragraphs[0].section_path == ["HR Policy", "Leave"]

    assert paragraphs[1].section_path == ["HR Policy", "Leave", "Eligibility"]

    assert paragraphs[2].section_path == ["HR Policy", "Benefits"]


def test_parse_list_items(parser):
    content = b"# Requirements\n\n- Laptop\n- VPN\n- Email"

    parsed = parser.parse(content, "text/markdown")

    items = [block for block in parsed.blocks if block.block_type == "list_item"]

    assert len(items) == 3
    assert [item.text for item in items] == ["Laptop", "VPN", "Email"]


def test_parse_markdown_table(parser):
    content = b"""# Approval Matrix

| Role | Limit |
| --- | --- |
| Manager | 5000 SAR |
| Director | 20000 SAR |
"""

    parsed = parser.parse(content, "text/markdown")

    table = next(block for block in parsed.blocks if block.block_type == "table")

    assert table.table_rows == [
        ["Role", "Limit"],
        ["Manager", "5000 SAR"],
        ["Director", "20000 SAR"],
    ]

    assert table.section_path == ["Approval Matrix"]


def test_parse_arabic_document(parser):
    content = """# سياسة الإجازات

يستحق الموظف 21 يوماً من الإجازة السنوية.
""".encode()

    parsed = parser.parse(content, "text/markdown", "ar")

    assert parsed.language == "ar"
    assert parsed.blocks[0].text == "سياسة الإجازات"
    assert "21 يوماً" in parsed.blocks[1].text


def test_block_order_is_preserved(parser):
    content = b"# Title\n\nParagraph\n\n- Item\n\n## Section"

    parsed = parser.parse(content, "text/markdown")

    indices = [block.block_index for block in parsed.blocks]

    assert indices == list(range(len(parsed.blocks)))


def test_parse_code_block(parser):
    content = b"# Example\n\n```python\nprint('hello')\n```"

    parsed = parser.parse(content, "text/markdown")

    code = parsed.blocks[1]

    assert code.block_type == "code"
    assert code.text == "print('hello')"


def test_empty_markdown_document(parser):
    parsed = parser.parse(b"", "text/markdown")

    assert parsed.blocks == []
