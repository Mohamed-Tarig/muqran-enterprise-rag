import pymupdf
import pytest

from app.ingestion.parsers.pdf import PDFParser


@pytest.fixture
def parser():
    return PDFParser()


@pytest.fixture
def pdf_content():
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((72, 72), "Muqran Leave Policy")

        page = document.new_page()
        page.insert_text((72, 72), "Annual leave: 21 days")

        return document.tobytes()


def test_pdf_supported_mime_type(parser):
    assert parser.supports("application/pdf")
    assert not parser.supports("text/markdown")


def test_pdf_text_extraction(parser, pdf_content):
    parsed = parser.parse(pdf_content, "application/pdf", "en")

    assert parsed.parser_name == "pymupdf"
    assert parsed.language == "en"
    assert len(parsed.blocks) == 2
    assert parsed.blocks[0].text == "Muqran Leave Policy"
    assert parsed.blocks[1].text == "Annual leave: 21 days"


def test_pdf_page_count(parser, pdf_content):
    parsed = parser.parse(pdf_content, "application/pdf")

    assert parsed.page_count == 2


def test_pdf_page_references(parser, pdf_content):
    parsed = parser.parse(pdf_content, "application/pdf")

    assert parsed.blocks[0].page_number == 1
    assert parsed.blocks[1].page_number == 2


def test_pdf_block_order(parser, pdf_content):
    parsed = parser.parse(pdf_content, "application/pdf")

    assert [b.block_index for b in parsed.blocks] == [0, 1]


def test_empty_pdf_rejected(parser):
    with pymupdf.open() as document:
        document.new_page()
        content = document.tobytes()

    with pytest.raises(ValueError, match="no extractable text"):
        parser.parse(content, "application/pdf")


def test_invalid_pdf_rejected(parser):
    with pytest.raises(pymupdf.FileDataError):
        parser.parse(
            b"Invalid PDF content",
            "application/pdf",
        )


def test_encrypted_pdf_rejected(parser):
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((72, 72), "Protected content")

        content = document.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw="owner-password",
            user_pw="user-password",
        )

    with pytest.raises(ValueError, match="Encrypted PDF"):
        parser.parse(content, "application/pdf")
