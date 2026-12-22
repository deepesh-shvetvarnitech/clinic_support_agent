import asyncio
from sqlalchemy import select, func
from app.db.session import AsyncSessionLocal
from app.models.knowledge_chunk import KnowledgeChunk
from app.models.knowledge_document import KnowledgeDocument

async def main():
    async with AsyncSessionLocal() as db:
        statement = (
            select(
                KnowledgeDocument.id,
                KnowledgeDocument.title,
                KnowledgeDocument.status,
                KnowledgeChunk.status,
                func.count(KnowledgeChunk.id),
            )
            .outerjoin(
                KnowledgeChunk,
                KnowledgeChunk.document_id == KnowledgeDocument.id,
            )
            .group_by(
                KnowledgeDocument.id,
                KnowledgeDocument.title,
                KnowledgeDocument.status,
                KnowledgeChunk.status,
            )
            .order_by(KnowledgeDocument.id)
        )

        result = await db.execute(statement)

        print("\n--- DOCUMENT AND CHUNK STATUS ---")

        for row in result.all():
            print(
                f"Document ID={row[0]} | "
                f"Title={row[1]} | "
                f"Document Status={row[2]} | "
                f"Chunk Status={row[3]} | "
                f"Chunks={row[4]}"
            )

asyncio.run(main())
