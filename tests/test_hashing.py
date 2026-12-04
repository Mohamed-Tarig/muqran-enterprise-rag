from app.ingestion.hashing import compute_content_hash


def test_hash_is_deterministic():
    content = b"Muqran Leave Policy"

    assert compute_content_hash(content) == compute_content_hash(content)


def test_content_change_produces_different_hash():
    original = b"Annual leave: 21 days"
    updated = b"Annual leave: 30 days"

    assert compute_content_hash(original) != compute_content_hash(updated)


def test_hash_length():
    assert len(compute_content_hash(b"Muqran")) == 64
