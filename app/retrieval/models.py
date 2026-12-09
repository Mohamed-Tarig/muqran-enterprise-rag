from dataclasses import dataclass, field


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: str
    score: float
    external_id: str
    title: str
    version_number: int
    text: str
    section_path: tuple[str, ...] = ()
    language: str | None = None
    page_start: int | None = None
    payload: dict = field(default_factory=dict, compare=False, repr=False)

    @classmethod
    def from_payload(cls, chunk_id: str, score: float, payload: dict):
        return cls(
            chunk_id=chunk_id,
            score=score,
            external_id=payload.get("external_id", ""),
            title=payload.get("title", ""),
            version_number=payload.get("version_number", 0),
            text=payload.get("text", ""),
            section_path=tuple(payload.get("section_path") or ()),
            language=payload.get("language"),
            page_start=payload.get("page_start"),
            payload=payload,
        )
