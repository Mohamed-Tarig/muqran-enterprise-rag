"""Integrity of the simulated corpus and the QA evaluation set.

Two levels of checks:

1. Authoring: every evidence span exists verbatim in the right document
   revision, and permissions in the dataset are consistent with the catalog.
2. Extraction: after rendering to DOCX/PDF and parsing back, every evidence
   span is still present. This measures ingestion quality, not just authoring.
"""

import json
import re
from datetime import datetime
from pathlib import Path

import pytest

from app.ingestion.connectors.filesystem import FilesystemConnector
from app.ingestion.normalization import normalize_text
from app.ingestion.processing import DocumentProcessor, create_parser_registry
from eval.datasets import build_muqran_qa
from scripts import build_corpus

DATASET = Path(build_muqran_qa.OUTPUT)
CATEGORIES = {
    "direct", "table", "cross_lingual", "multi_doc", "multi_part",
    "version_update", "history", "stale_source", "conflict", "restricted",
    "unanswerable", "ocr",
}  # fmt: skip
DOCUMENT_TYPES = {
    "policy",
    "authority_matrix",
    "procedure",
    "runbook",
    "plan",
    "form",
    "guide",
    "knowledge_article",
    "handbook",
    "faq",
}
ACCESS_GROUPS = {
    "all_employees", "hr_managers", "it_admins", "it_managers",
    "operations_managers", "executives",
}  # fmt: skip


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", normalize_text(text)).strip()


@pytest.fixture(scope="module")
def catalog():
    return {doc.external_id: doc for doc in build_corpus.load_catalog()}


@pytest.fixture(scope="module")
def records():
    return [
        json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines()
    ]


def as_of(record) -> datetime:
    return datetime.fromisoformat(record["as_of"] + "T23:59:59+03:00")


def revision_text(catalog, reference: str, when: datetime) -> str:
    """Master Markdown for ``ID`` (current at ``when``) or ``ID@vN``."""
    external_id, _, pinned = reference.partition("@")
    document = catalog[external_id]
    if pinned:
        revision = next(r for r in document.revisions if f".{pinned}." in r.file)
    else:
        revision = document.revision_at(when)
    assert revision is not None, f"{reference} not published at {when}"
    return (document.directory / revision.file).read_text(encoding="utf-8")


# --- catalog ------------------------------------------------------------------


def test_catalog_ids_are_unique():
    ids = [doc.external_id for doc in build_corpus.load_catalog()]
    assert len(ids) == len(set(ids))


def test_catalog_revision_files_exist_and_are_ordered(catalog):
    for document in catalog.values():
        assert document.access_group in ACCESS_GROUPS, document.external_id
        assert document.document_type in DOCUMENT_TYPES, document.external_id
        dates = [r.source_updated_at for r in document.revisions]
        assert dates == sorted(dates), document.external_id
        for revision in document.revisions:
            assert (document.directory / revision.file).is_file(), revision.file


def test_revision_at_picks_latest_published(catalog):
    policy = catalog["HR-POL-001"]
    tz = policy.revisions[0].source_updated_at.tzinfo

    assert policy.revision_at(datetime(2025, 12, 31, tzinfo=tz)) is None
    assert policy.revision_at(datetime(2026, 6, 30, tzinfo=tz)).file.endswith("v1.md")
    assert policy.revision_at(datetime(2026, 12, 9, tzinfo=tz)).file.endswith("v2.md")


# --- dataset ------------------------------------------------------------------


def test_dataset_file_is_up_to_date(records):
    assert records == build_muqran_qa.build(), (
        "run: python -m eval.datasets.build_muqran_qa"
    )


def test_dataset_schema(records):
    assert len({r["id"] for r in records}) == len(records)
    for record in records:
        assert record["category"] in CATEGORIES, record["id"]
        assert record["language"] in {"ar", "en"}, record["id"]
        assert set(record["user_groups"]) <= ACCESS_GROUPS, record["id"]
        if record["answerable"]:
            assert record["evidence"], f"{record['id']}: answerable without evidence"


def test_evidence_and_distractors_exist_verbatim(catalog, records):
    missing = []
    for record in records:
        for kind in ("evidence", "distractors"):
            for span in record[kind]:
                when = as_of(record)
                reference = span["external_id"]
                if kind == "distractors" and "superseded" in span.get("reason", ""):
                    # Superseded text must be in an older revision and must
                    # no longer be in the current one.
                    document = catalog[reference]
                    current = document.revision_at(when)
                    older = [
                        (document.directory / r.file).read_text(encoding="utf-8")
                        for r in document.revisions
                        if r.source_updated_at < current.source_updated_at
                    ]
                    found = any(
                        squash(span["text"]) in squash(t) for t in older
                    ) and squash(span["text"]) not in squash(
                        revision_text(catalog, reference, when)
                    )
                else:
                    found = squash(span["text"]) in squash(
                        revision_text(catalog, reference, when)
                    )
                if not found:
                    missing.append(f"{record['id']} {kind} {reference}: {span['text']}")

    assert not missing, "\n".join(missing)


def test_evidence_is_visible_to_the_asking_user(catalog, records):
    for record in records:
        groups = set(record["user_groups"])
        for span in record["evidence"]:
            document = catalog[span["external_id"].partition("@")[0]]
            assert document.access_group in groups, (
                f"{record['id']}: evidence {document.external_id} needs "
                f"{document.access_group}"
            )


def test_restricted_distractors_are_really_hidden(catalog, records):
    for record in records:
        groups = set(record["user_groups"])
        for span in record["distractors"]:
            if span["reason"].startswith("restricted"):
                document = catalog[span["external_id"]]
                assert document.access_group not in groups, record["id"]


def test_dataset_covers_every_challenge(records):
    categories = {r["category"] for r in records}
    assert categories == CATEGORIES
    assert sum(not r["answerable"] for r in records) >= 10
    assert {r["language"] for r in records} == {"ar", "en"}


# --- extraction ----------------------------------------------------------------


@pytest.fixture(scope="module")
def parsed_snapshot(tmp_path_factory):
    try:
        build_corpus._font_archive()
    except FileNotFoundError:
        pytest.skip("PDF rendering font not available")

    out = tmp_path_factory.mktemp("corpus")
    build_corpus.build(datetime.fromisoformat("2026-12-09T23:59:59+03:00"), out)

    processor = DocumentProcessor(create_parser_registry())
    texts: dict[str, str | None] = {}
    for source in ("corporate", "it", "operations"):
        connector = FilesystemConnector(out / source)
        for document in connector.list_documents():
            try:
                parsed = processor.process(
                    connector.fetch_document(document),
                    document.mime_type,
                    document.language,
                )
            except ValueError:
                texts[document.external_id] = None  # e.g. scanned PDF
                continue
            texts[document.external_id] = squash(
                "\n".join(block.text for block in parsed.blocks)
            )
    return texts


def test_every_current_document_is_parseable_except_scans(parsed_snapshot, catalog):
    failed = {doc_id for doc_id, text in parsed_snapshot.items() if text is None}
    scans = {d.external_id for d in catalog.values() if d.format == "scanned-pdf"}
    assert failed == scans


def test_evidence_survives_rendering_and_parsing(parsed_snapshot, records):
    lost = []
    for record in records:
        if record["requires"]:
            continue  # needs OCR or version history
        for span in record["evidence"]:
            text = parsed_snapshot[span["external_id"]]
            if squash(span["text"]) not in text:
                lost.append(f"{record['id']} {span['external_id']}: {span['text']}")

    assert not lost, "Evidence lost during extraction:\n" + "\n".join(lost)
