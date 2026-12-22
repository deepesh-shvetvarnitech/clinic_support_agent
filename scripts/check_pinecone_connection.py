from pinecone import Pinecone

from app.core.config import settings

if settings.pinecone_api_key is None:
    raise RuntimeError("PINECONE_API_KEY is not configured.")

client = Pinecone(
    api_key=settings.pinecone_api_key.get_secret_value()
)

print("\nPINECONE CONNECTION: SUCCESS")

indexes = client.list_indexes()

print("\nAVAILABLE INDEXES:")

for index in indexes:
    print(
        "Name:", index.name,
        "| Dimension:", index.dimension,
        "| Metric:", index.metric,
        "| Status:", index.status
    )

