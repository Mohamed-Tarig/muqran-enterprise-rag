from concurrent.futures import ThreadPoolExecutor

import pytest

from app.storage.artifacts.local import LocalArtifactStore


@pytest.fixture
def artifact_store(tmp_path):
    return LocalArtifactStore(tmp_path)


def test_store_and_retrieve(artifact_store):
    content = b"Muqran enterprise document"

    uri = artifact_store.put(content)

    assert uri.startswith("artifact://sha256/")
    assert artifact_store.exists(uri)
    assert artifact_store.get(uri) == content


def test_artifact_deduplication(artifact_store, tmp_path):
    content = b"Identical document content"

    uri_a = artifact_store.put(content)
    uri_b = artifact_store.put(content)

    assert uri_a == uri_b

    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert len(files) == 1


def test_different_content_creates_new_artifact(artifact_store):
    original = b"Annual leave: 21 days"
    updated = b"Annual leave: 30 days"

    uri_a = artifact_store.put(original)
    uri_b = artifact_store.put(updated)

    assert uri_a != uri_b
    assert artifact_store.get(uri_a) == original
    assert artifact_store.get(uri_b) == updated


def test_invalid_artifact_uri_rejected(artifact_store):
    invalid_uris = [
        "file:///etc/passwd",
        "artifact://sha256/../../etc/passwd",
        "artifact://sha256/invalid_hash",
    ]

    for uri in invalid_uris:
        with pytest.raises(ValueError):
            artifact_store.get(uri)


def test_missing_artifact_detected(artifact_store):
    uri = "artifact://sha256/" + "a" * 64

    assert not artifact_store.exists(uri)

    with pytest.raises(FileNotFoundError):
        artifact_store.get(uri)


def test_corrupted_artifact_detected(artifact_store, tmp_path):
    uri = artifact_store.put(b"Original content")
    content_hash = uri.rsplit("/", 1)[-1]

    path = tmp_path / content_hash[:2] / content_hash
    path.write_bytes(b"Corrupted content")

    with pytest.raises(ValueError, match="Artifact integrity check failed"):
        artifact_store.get(uri)


def test_concurrent_artifact_writes(artifact_store, tmp_path):
    content = b"Concurrent artifact storage test"

    with ThreadPoolExecutor(max_workers=8) as executor:
        uris = list(executor.map(artifact_store.put, [content] * 20))

    assert len(set(uris)) == 1
    assert artifact_store.get(uris[0]) == content

    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert len(files) == 1


def test_put_repairs_corrupted_artifact(artifact_store):
    content = b"Original content"
    uri = artifact_store.put(content)

    path = artifact_store._get_path(uri)
    path.write_bytes(b"Corrupted content")

    assert artifact_store.put(content) == uri
    assert artifact_store.get(uri) == content
