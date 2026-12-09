import uuid
from datetime import UTC, datetime

import pytest

from app.chunking import StructureAwareChunker
from app.indexing import Indexer, IndexGeneration, QdrantVectorIndex, VersionMetadata
from app.indexing.indexer import compose_embedding_text
from app.ingestion.parsers.models import DocumentBlock, ParsedDocument
from tests.fakes import FakeEmbedder


def parsed(*paragraphs):
    return ParsedDocument(
        parser_name="test",
        parser_version="1",
        mime_type="text/markdown",
        blocks=[
            DocumentBlock(
                block_index=i,
                block_type="paragraph",
                text=text,
                section_path=["Policy", f"Section {i}"],
            )
            for i, text in enumerate(paragraphs)
        ],
    )


def metadata(document_id, version_number=1, groups=("all_employees",), active=False):
    return VersionMetadata(
        document_id=document_id,
        version_id=uuid.uuid4(),
        version_number=version_number,
        external_id="POL-1",
        title="Policy",
        department="HR",
        language="en",
        document_type="policy",
        access_groups=list(groups),
        effective_from=datetime(2026, 1, 1, tzinfo=UTC),
        is_active=active,
    )


LONG = "Annual leave entitlement is twenty five working days for every grade. " * 4


@pytest.fixture
def indexer(qdrant_client, test_collection_prefix):
    chunker = StructureAwareChunker()
    generation = IndexGeneration.of(
        chunker, "fake-embedder", prefix=test_collection_prefix
    )
    indexer = Indexer(
        chunker=chunker,
        embedder=FakeEmbedder(),
        vector_index=QdrantVectorIndex(qdrant_client, generation.collection),
        generation=generation,
    )
    indexer.ensure_ready()
    return indexer


def search(indexer, text, groups=("all_employees",), active_only=True):
    vector = indexer.embedder.embed_query(text)
    return indexer.vector_index.search(vector, list(groups), active_only=active_only)


def test_new_version_points_are_invisible_until_activated(indexer):
    meta = metadata(uuid.uuid4())
    indexer.index_version(meta, parsed(LONG))

    assert search(indexer, "annual leave") == []

    indexer.vector_index.sync_document(
        meta.document_id, meta.version_id, ["all_employees"]
    )
    hits = search(indexer, "annual leave")

    assert hits and hits[0].payload["version_id"] == str(meta.version_id)
    assert hits[0].payload["text"].startswith("Annual leave")


def test_activation_hides_previous_version(indexer):
    document_id = uuid.uuid4()
    v1, v2 = metadata(document_id, 1), metadata(document_id, 2)
    indexer.index_version(v1, parsed(LONG))
    indexer.index_version(v2, parsed(LONG.replace("twenty five", "thirty")))
    index = indexer.vector_index

    index.sync_document(document_id, v1.version_id, ["all_employees"])
    assert {h.payload["version_id"] for h in search(indexer, "leave")} == {
        str(v1.version_id)
    }

    index.sync_document(document_id, v2.version_id, ["all_employees"])
    assert {h.payload["version_id"] for h in search(indexer, "leave")} == {
        str(v2.version_id)
    }


def test_search_filters_by_access_group(indexer):
    meta = metadata(uuid.uuid4(), groups=("hr_managers",))
    indexer.index_version(meta, parsed(LONG))
    indexer.vector_index.sync_document(
        meta.document_id, meta.version_id, ["hr_managers"]
    )

    assert search(indexer, "leave", groups=["all_employees"]) == []
    assert search(indexer, "leave", groups=[]) == []
    assert search(indexer, "leave", groups=["all_employees", "hr_managers"])


def test_acl_change_is_applied_by_sync(indexer):
    meta = metadata(uuid.uuid4())
    indexer.index_version(meta, parsed(LONG))
    index = indexer.vector_index
    index.sync_document(meta.document_id, meta.version_id, ["all_employees"])

    index.sync_document(meta.document_id, meta.version_id, ["executives"])

    assert search(indexer, "leave") == []


def test_deactivating_document_hides_all_points(indexer):
    meta = metadata(uuid.uuid4())
    indexer.index_version(meta, parsed(LONG))
    indexer.vector_index.sync_document(
        meta.document_id, meta.version_id, ["all_employees"]
    )

    indexer.vector_index.sync_document(meta.document_id, None, ["all_employees"])

    assert search(indexer, "leave") == []


def test_reindexing_removes_leftover_points(indexer):
    meta = metadata(uuid.uuid4())
    sections = [LONG] * 6
    first = indexer.index_version(meta, parsed(*sections))
    second = indexer.index_version(meta, parsed(LONG))

    assert len(first) > len(second)
    assert indexer.vector_index.count() == len(second)


def test_reindexing_is_idempotent(indexer):
    meta = metadata(uuid.uuid4())
    first = indexer.index_version(meta, parsed(LONG, LONG))
    second = indexer.index_version(meta, parsed(LONG, LONG))

    assert [c.id for c in first] == [c.id for c in second]
    assert indexer.vector_index.count() == len(first)


def test_reindexing_active_version_keeps_it_visible(indexer):
    meta = metadata(uuid.uuid4(), active=True)
    indexer.index_version(meta, parsed(LONG))

    assert search(indexer, "leave")


def test_dimension_mismatch_is_rejected(indexer):
    with pytest.raises(ValueError, match="dimension"):
        indexer.vector_index.ensure_collection(indexer.embedder.dimension + 1)


def test_contextual_header_prefixes_title_and_section():
    chunk = StructureAwareChunker().chunk(parsed("Twenty five days."))[0]

    text = compose_embedding_text("Leave Policy", chunk, contextual_header=True)

    assert text.startswith("Leave Policy\nPolicy > Section 0\n\n")
    assert compose_embedding_text("Leave Policy", chunk, False) == chunk.text
