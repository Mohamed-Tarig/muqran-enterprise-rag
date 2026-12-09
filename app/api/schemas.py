"""Public request and response shapes.

The response is deliberately narrower than ``Answer``: no passages, no
scores, no warnings. Citations identify documents the user is already
allowed to read; operators find the rest in logs, metrics and the audit
table.
"""

from typing import Literal

from pydantic import BaseModel, Field

from app.generation.service import MAX_QUESTION_CHARS


class AskRequest(BaseModel):
    # Only the question. Groups, user and language are never taken from the
    # request body.
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)

    model_config = {"extra": "forbid"}


class CitationOut(BaseModel):
    number: int
    document_id: str
    title: str
    version: int
    document_type: str | None
    section: list[str]


class AskResponse(BaseModel):
    request_id: str
    status: Literal["answered", "conflict", "insufficient_evidence"]
    answer: str
    language: str
    citations: list[CitationOut]


class FeedbackRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=64)
    rating: Literal[-1, 1]
    comment: str | None = Field(default=None, max_length=2000)

    model_config = {"extra": "forbid"}


class MeResponse(BaseModel):
    email: str
    display_name: str
    department: str | None
    groups: list[str]
