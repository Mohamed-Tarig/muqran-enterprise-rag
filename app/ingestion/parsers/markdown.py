from markdown_it import MarkdownIt

from app.ingestion.parsers.base import DocumentParser
from app.ingestion.parsers.models import (
    DocumentBlock,
    ParsedDocument,
)


class MarkdownParser(DocumentParser):
    name = "markdown-it"
    version = "1.0"

    def __init__(self):
        self.parser = MarkdownIt("commonmark").enable("table")

    def supports(self, mime_type: str) -> bool:
        return mime_type in {
            "text/markdown",
            "text/x-markdown",
        }

    def parse(
        self,
        content: bytes,
        mime_type: str,
        language: str | None = None,
    ) -> ParsedDocument:
        text = content.decode("utf-8-sig")
        tokens = self.parser.parse(text)

        blocks = []
        sections = []
        list_depth = 0

        i = 0

        while i < len(tokens):
            token = tokens[i]

            if token.type == "heading_open":
                level = int(token.tag[1:])
                heading = tokens[i + 1].content.strip()

                while sections and sections[-1][0] >= level:
                    sections.pop()

                sections.append((level, heading))

                blocks.append(
                    DocumentBlock(
                        block_index=len(blocks),
                        block_type="heading",
                        text=heading,
                        heading_level=level,
                        section_path=[title for _, title in sections],
                    )
                )

                i += 3
                continue

            if token.type == "list_item_open":
                list_depth += 1

            elif token.type == "list_item_close":
                list_depth -= 1

            elif token.type == "paragraph_open":
                paragraph = tokens[i + 1].content.strip()

                if paragraph:
                    blocks.append(
                        DocumentBlock(
                            block_index=len(blocks),
                            block_type=("list_item" if list_depth > 0 else "paragraph"),
                            text=paragraph,
                            section_path=[title for _, title in sections],
                        )
                    )

                i += 3
                continue

            elif token.type == "table_open":
                rows = []
                row = []

                i += 1

                while i < len(tokens) and tokens[i].type != "table_close":
                    current = tokens[i]

                    if current.type == "tr_open":
                        row = []

                    elif current.type == "inline":
                        row.append(current.content.strip())

                    elif current.type == "tr_close":
                        rows.append(row)

                    i += 1

                table_text = "\n".join(" | ".join(row) for row in rows)

                blocks.append(
                    DocumentBlock(
                        block_index=len(blocks),
                        block_type="table",
                        text=table_text,
                        section_path=[title for _, title in sections],
                        table_rows=rows,
                    )
                )

            elif token.type in {"fence", "code_block"}:
                blocks.append(
                    DocumentBlock(
                        block_index=len(blocks),
                        block_type="code",
                        text=token.content.rstrip("\n"),
                        section_path=[title for _, title in sections],
                    )
                )

            i += 1

        return ParsedDocument(
            parser_name=self.name,
            parser_version=self.version,
            mime_type=mime_type,
            language=language,
            blocks=blocks,
        )
