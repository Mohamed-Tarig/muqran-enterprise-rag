import pytest

from app.ingestion.parsers.markdown import MarkdownParser
from app.ingestion.parsers.registry import (
    ParserRegistry,
    UnsupportedDocumentTypeError,
)


@pytest.fixture
def registry():
    return ParserRegistry([MarkdownParser()])


def test_registry_selects_correct_parser(registry):
    parser = registry.get_parser("text/markdown")

    assert isinstance(parser, MarkdownParser)


def test_registry_normalizes_mime_type(registry):
    parser = registry.get_parser("Text/Markdown; charset=utf-8")

    assert isinstance(parser, MarkdownParser)


def test_registry_rejects_unsupported_type(registry):
    with pytest.raises(UnsupportedDocumentTypeError):
        registry.get_parser("application/pdf")


def test_registry_parses_document(registry):
    parsed = registry.parse(
        content=b"# Muqran Knowledge Hub",
        mime_type="text/markdown",
        language="en",
    )

    assert parsed.parser_name == "markdown-it"
    assert parsed.mime_type == "text/markdown"
    assert parsed.language == "en"
    assert parsed.blocks[0].text == "Muqran Knowledge Hub"
