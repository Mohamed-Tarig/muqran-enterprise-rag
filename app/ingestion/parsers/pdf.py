import pymupdf

from app.ingestion.parsers.base import DocumentParser
from app.ingestion.parsers.models import (
    DocumentBlock,
    ParsedDocument,
)


class PDFParser(DocumentParser):
    name = "pymupdf"
    version = "1.0"

    def supports(self, mime_type: str) -> bool:
        return mime_type == "application/pdf"

    def parse(
        self,
        content: bytes,
        mime_type: str,
        language: str | None = None,
    ) -> ParsedDocument:
        blocks = []

        with pymupdf.open(
            stream=content,
            filetype="pdf",
        ) as document:
            if document.needs_pass:
                raise ValueError("Encrypted PDF is not supported")

            page_count = len(document)

            for page_index, page in enumerate(document):
                page_blocks = page.get_text(
                    "blocks",
                    sort=True,
                )

                for raw_block in page_blocks:
                    if raw_block[6] != 0:
                        continue

                    text = raw_block[4].strip()

                    if not text:
                        continue

                    blocks.append(
                        DocumentBlock(
                            block_index=len(blocks),
                            block_type="paragraph",
                            text=text,
                            page_number=page_index + 1,
                        )
                    )

        if not blocks:
            raise ValueError("PDF contains no extractable text")

        return ParsedDocument(
            parser_name=self.name,
            parser_version=self.version,
            mime_type=mime_type,
            language=language,
            page_count=page_count,
            blocks=blocks,
        )
