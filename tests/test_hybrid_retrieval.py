"""Lexical encoding, hybrid search with ACL filtering, query expansion and
reranking."""

import uuid

import pytest

from app.chunking import StructureAwareChunker
from app.generation.llm import Completion, GenerationError
from app.indexing import Indexer, IndexGeneration, QdrantVectorIndex
from app.retrieval import HybridRetriever
from app.retrieval.expansion import QueryTranslator
from app.retrieval.lexical import (
    encode_document,
    encode_query,
    normalize,
    term_index,
    tokenize,
)
from app.retrieval.models import RetrievedChunk
from tests.fakes import FakeEmbedder
from tests.test_vector_index import metadata, parsed

# --- tokenizer --------------------------------------------------------------


def test_arabic_spelling_variants_normalize_to_one_form():
    assert normalize("الإجازة") == normalize("الاجازه") == normalize("الإِجَازَة")
    assert normalize("٨٠٬٠٠٠") == "80000"
    assert normalize("80,000") == "80000"


def test_arabic_prefixes_and_suffixes_are_stripped():
    assert tokenize("والإجازات") == tokenize("الإجازة") == tokenize("إجازة")


def test_document_ids_are_kept_whole_and_split():
    terms = tokenize("See OPS-POL-002 v2")
    assert "ops-pol-002" in terms
    assert {"ops", "pol", "002"} <= set(terms)


def test_stopwords_are_dropped_in_both_languages():
    assert tokenize("What is the policy?") == ["policy"]
    assert tokenize("ما هي السياسة؟") == ["سياس"]


def test_term_index_is_stable_across_processes():
    # Python's hash() is salted per process; the index must not be. Pinned:
    # changing the hash would silently break every existing BM25 index.
    assert term_index("leave") == 2_556_232_202


def test_bm25_saturates_term_frequency():
    once = dict(zip(*vars(encode_document("leave policy")).values(), strict=True))
    many = dict(
        zip(*vars(encode_document("leave " * 20 + "policy")).values(), strict=True)
    )
    leave = term_index("leave")
    assert many[leave] > once[leave]
    assert many[leave] < 20 * once[leave]  # not linear in frequency


def test_query_vector_has_one_weight_per_distinct_term():
    vector = encode_query("leave leave policy")
    assert sorted(vector.values) == [1.0, 1.0]


# --- hybrid search in Qdrant ----------------------------------------------------


@pytest.fixture
def lexical_indexer(qdrant_client, test_collection_prefix):
    chunker = StructureAwareChunker()
    generation = IndexGeneration.of(
        chunker, "fake-embedder", prefix=test_collection_prefix, lexical=True
    )
    indexer = Indexer(
        chunker=chunker,
        embedder=FakeEmbedder(),
        vector_index=QdrantVectorIndex(
            qdrant_client, generation.collection, lexical=True
        ),
        generation=generation,
    )
    indexer.ensure_ready()
    return indexer


def index(indexer, external_id, text, groups=("all_employees",)):
    meta = metadata(uuid.uuid4(), groups=groups)
    meta = type(meta)(**{**vars(meta), "external_id": external_id})
    indexer.index_version(meta, parsed(text))
    indexer.vector_index.sync_document(meta.document_id, meta.version_id, list(groups))


class AllowAll:
    def filter(self, chunks, user_groups):
        return chunks


def retriever(indexer, mode, **kwargs):
    return HybridRetriever(
        indexer.embedder, indexer.vector_index, AllowAll(), mode=mode, **kwargs
    )


def test_generation_name_marks_lexical():
    chunker = StructureAwareChunker()
    plain = IndexGeneration.of(chunker, "m")
    lexical = IndexGeneration.of(chunker, "m", lexical=True)
    assert lexical.collection != plain.collection
    assert lexical.name.endswith("-bm25")


def test_lexical_search_finds_exact_document_id(lexical_indexer):
    filler = "Employees follow the procurement rules for purchases. " * 3
    index(lexical_indexer, "OPS-POL-002", filler)
    index(lexical_indexer, "OPS-POL-003", filler)

    got = retriever(lexical_indexer, "lexical").retrieve(
        "OPS-POL-003", ["all_employees"], 2
    )

    assert got[0].external_id == "OPS-POL-003"


def test_hybrid_search_never_returns_restricted_chunks(lexical_indexer):
    secret = "Salary band G5 ranges from 22000 to 31000 per month. " * 3
    index(lexical_indexer, "HR-POL-003", secret, groups=("hr_managers",))
    index(lexical_indexer, "HR-POL-001", "Annual leave is 25 days. " * 5)

    for mode in ("lexical", "hybrid"):
        got = retriever(lexical_indexer, mode).retrieve(
            "HR-POL-003 salary band G5", ["all_employees"], 5
        )
        assert "HR-POL-003" not in {c.external_id for c in got}
        assert got  # the readable document is still found


def test_lexical_modes_need_a_bm25_generation(qdrant_client, test_collection_prefix):
    index = QdrantVectorIndex(qdrant_client, f"{test_collection_prefix}__x")
    with pytest.raises(ValueError, match="BM25"):
        HybridRetriever(FakeEmbedder(), index, AllowAll(), mode="hybrid")


def test_retriever_requires_a_guard(lexical_indexer):
    with pytest.raises(ValueError, match="guard"):
        HybridRetriever(lexical_indexer.embedder, lexical_indexer.vector_index, None)


# --- query expansion ----------------------------------------------------------


class FakeLLM:
    def __init__(self, translation=None, fail=False):
        self.translation = translation
        self.fail = fail
        self.calls = []

    def complete_json(self, messages, schema):
        self.calls.append(messages)
        if self.fail:
            raise GenerationError("down")
        return Completion({"translation": self.translation}, "fake", 10, 5, 1.0)


def test_translation_targets_the_other_language():
    llm = FakeLLM("من يعتمد العقد؟")
    expanded = QueryTranslator(llm).expand("Who approves the contract?")

    assert expanded == ["Who approves the contract?", "من يعتمد العقد؟"]
    assert "Arabic" in llm.calls[0][0]["content"]


def test_failed_translation_degrades_to_the_original_query_and_retries():
    llm = FakeLLM(fail=True)
    translator = QueryTranslator(llm)

    assert translator.expand("Who approves?") == ["Who approves?"]
    llm.fail, llm.translation = False, "من يعتمد؟"
    assert translator.expand("Who approves?") == ["Who approves?", "من يعتمد؟"]


def test_translations_are_cached():
    llm = FakeLLM("سؤال")
    translator = QueryTranslator(llm)
    translator.expand("question")
    translator.expand("question")
    assert len(llm.calls) == 1


def test_hybrid_search_uses_both_languages(lexical_indexer):
    index(lexical_indexer, "OPS-POL-002", "يعتمد مدير العمليات المشتريات. " * 5)
    llm = FakeLLM("من يعتمد المشتريات")

    plain = retriever(lexical_indexer, "lexical").retrieve(
        "Who approves purchases", ["all_employees"], 3
    )
    expanded = retriever(
        lexical_indexer, "hybrid", translator=QueryTranslator(llm)
    ).retrieve("Who approves purchases", ["all_employees"], 3)

    assert plain == []  # no shared terms across languages
    assert expanded[0].external_id == "OPS-POL-002"


# --- reranking ------------------------------------------------------------------


def chunk(external_id, text):
    return RetrievedChunk(
        chunk_id=external_id,
        score=0.5,
        external_id=external_id,
        title=external_id,
        version_number=1,
        text=text,
    )


class FakeIndex:
    lexical = True

    def __init__(self, chunks):
        self.chunks = chunks

    def search(self, vector, groups, limit):
        from app.indexing.vector_index import SearchHit

        return [
            SearchHit(
                c.chunk_id,
                c.score,
                {
                    "external_id": c.external_id,
                    "title": c.title,
                    "text": c.text,
                    "version_number": 1,
                },
            )
            for c in self.chunks
        ][:limit]


class KeywordReranker:
    def score(self, query, texts):
        return [float("right" in t) for t in texts]


class DroppingGuard:
    def __init__(self, drop):
        self.drop = drop

    def filter(self, chunks, user_groups):
        return [c for c in chunks if c.external_id != self.drop]


def test_reranker_reorders_only_authorized_candidates():
    chunks = [chunk("A", "wrong"), chunk("B", "right but revoked"), chunk("C", "right")]
    r = HybridRetriever(
        FakeEmbedder(),
        FakeIndex(chunks),
        DroppingGuard("B"),
        mode="dense",
        reranker=KeywordReranker(),
        rerank_candidates=3,
    )

    got = r.retrieve("q", ["all_employees"], 2)

    assert [c.external_id for c in got] == ["C", "A"]
    assert got[0].score == 1.0
    assert r.name == "dense+rerank"
