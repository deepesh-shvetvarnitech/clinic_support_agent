from pinecone import Pinecone
from app.core.config import settings

client = Pinecone(
    api_key=settings.pinecone_api_key.get_secret_value()
)

for name in [
    "advanced-rag-document-qa",
    "rag-document-qa",
    "rag-document",
]:
    details = client.indexes.describe(name)

    print("\nINDEX:", name)
    print("HOST:", details.host)
    print("CLOUD:", details.deployment.cloud)
    print("REGION:", details.deployment.region)
    print("READY:", details.status.ready)

