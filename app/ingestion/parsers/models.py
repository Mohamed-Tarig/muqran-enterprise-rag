from typing import Literal

from pydantic import BaseModel, Field

BlockType = Literal[
    "heading",
    "paragraph",
    "list_item",
    "table",
    "code",
]


class DocumentBlock(BaseModel):
    block_index: int = Field(ge=0)
    block_type: BlockType
    text: str

    page_number: int | None = Field(default=None, ge=1)

    heading_level: int | None = Field(
        default=None,
        ge=1,
        le=6,
    )

    section_path: list[str] = Field(default_factory=list)

    table_rows: list[list[str]] | None = None


class ParsedDocument(BaseModel):
    schema_version: str = "1.0"

    parser_name: str
    parser_version: str

    mime_type: str

    language: str | None = None
    page_count: int | None = Field(default=None, ge=1)

    blocks: list[DocumentBlock] = Field(default_factory=list)
