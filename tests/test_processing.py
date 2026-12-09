import pytest

from app.ingestion.normalization import NORMALIZATION_VERSION
from app.ingestion.parsers.registry import UnsupportedDocumentTypeError
from app.ingestion.processing import DocumentProcessor, create_parser_registry


@pytest.fixture
def processor():
    return DocumentProcessor(create_parser_registry())


def test_processes_markdown_into_structured_blocks(processor):
    content = b"# Leave Policy\n\nEmployees receive 30 days of annual leave.\n"

    document = processor.process(content, "text/markdown", language="en")

    assert document.parser_name == "markdown-it"
    assert [block.block_type for block in document.blocks] == [
        "heading",
        "paragraph",
    ]
    assert document.blocks[1].section_path == ["Leave Policy"]


def test_output_is_normalized(processor):
    # Zero-width space, soft hyphen and repeated spaces are formatting noise.
    content = "# Title\n\nAnnual{zwsp}   leave{shy} policy\n".format(
        zwsp="\N{ZERO WIDTH SPACE}", shy="\N{SOFT HYPHEN}"
    ).encode()

    document = processor.process(content, "text/markdown")

    assert document.blocks[1].text == "Annual leave policy"


def test_preserves_arabic_text_and_diacritics(processor):
    text = "سياسة الإجازات: يستحق المُوظَّف ٣٠ يوماً"
    content = f"# الإجازات\n\n{text}\n".encode()

    document = processor.process(content, "text/markdown", language="ar")

    assert document.blocks[0].text == "الإجازات"
    assert document.blocks[1].text == text


def test_rejects_empty_content(processor):
    with pytest.raises(ValueError, match="empty"):
        processor.process(b"", "text/markdown")


def test_rejects_document_without_text(processor):
    # Only invisible characters: parses, but nothing is left after normalization.
    content = "\N{ZERO WIDTH SPACE}\n\n\N{ZERO WIDTH NO-BREAK SPACE}\n".encode()

    with pytest.raises(ValueError, match="no content"):
        processor.process(content, "text/markdown")


def test_rejects_unsupported_mime_type(processor):
    with pytest.raises(UnsupportedDocumentTypeError):
        processor.process(b"data", "application/x-unknown")


def test_parser_identity_matches_parser_attributes():
    # The worker reuses a parse checkpoint only when the stored parser name and
    # version equal the registered parser's attributes, so they must agree.
    registry = create_parser_registry()
    processor = DocumentProcessor(registry)

    document = processor.process(b"# A\n\ntext\n", "text/markdown")
    parser = registry.get_parser("text/markdown")

    assert (document.parser_name, document.parser_version) == (
        parser.name,
        parser.version,
    )
    assert NORMALIZATION_VERSION
