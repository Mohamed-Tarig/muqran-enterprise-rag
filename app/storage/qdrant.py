from qdrant_client import QdrantClient

from app.core.config import settings

client = QdrantClient(
    url=settings.qdrant_url,
    timeout=3,
)


def check_qdrant() -> bool:
    client.get_collections()
    return True
