import re
from io import BytesIO

from docx import Document

from app.ingestion.parsers.base import DocumentParser
from app.ingestion.parsers.models import (
    DocumentBlock,
    ParsedDocument,
)

DOCX_MIME_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)


class DOCXParser(DocumentParser):
    name = "python-docx"
    version = "1.0"

    def supports(self, mime_type: str) -> bool:
        return mime_type == DOCX_MIME_TYPE

    def parse(
        self,
        content: bytes,
        mime_type: str,
        language: str | None = None,
    ) -> ParsedDocument:
        document = Document(BytesIO(content))

        blocks = []
        sections = []

        for item in document.iter_inner_content():
            if hasattr(item, "paragraph_format"):
                text = item.text.strip()

                if not text:
                    continue

                style = item.style.name if item.style else ""

                heading_match = re.fullmatch(r"Heading ([1-6])", style)

                heading_level = None
                block_type = "paragraph"

                if heading_match:
                    heading_level = int(heading_match.group(1))

                    while sections and sections[-1][0] >= heading_level:
                        sections.pop()

                    sections.append((heading_level, text))
                    block_type = "heading"

                elif style.startswith("List") or item._p.xpath("./w:pPr/w:numPr"):
                    block_type = "list_item"

                blocks.append(
                    DocumentBlock(
                        block_index=len(blocks),
                        block_type=block_type,
                        text=text,
                        heading_level=heading_level,
                        section_path=[title for _, title in sections],
                    )
                )

            else:
                rows = [[cell.text.strip() for cell in row.cells] for row in item.rows]

                table_text = "\n".join(" | ".join(row) for row in rows)

                blocks.append(
                    DocumentBlock(
                        block_index=len(blocks),
                        block_type="table",
                        text=table_text,
                        table_rows=rows,
                        section_path=[title for _, title in sections],
                    )
                )

        return ParsedDocument(
            parser_name=self.name,
            parser_version=self.version,
            mime_type=mime_type,
            language=language,
            blocks=blocks,
        )
