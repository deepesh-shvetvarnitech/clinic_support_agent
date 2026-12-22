import asyncio
from sqlalchemy import select
from app.db.session import AsyncSessionLocal
from app.models import Message, KnowledgeSourceTrace

async def main():
    async with AsyncSessionLocal() as db:
        message = await db.scalar(
            select(Message).where(Message.id == 18)
        )

        print("\n--- MESSAGE DETAILS ---")

        if message is None:
            print("Message 18 not found")
            return

        print(f"Message ID: {message.id}")
        print(f"Sender: {message.sender_type}")
        print(f"Conversation ID: {message.conversation_id}")

        result = await db.scalars(
            select(KnowledgeSourceTrace)
            .where(KnowledgeSourceTrace.message_id == 18)
        )

        sources = result.all()

        print("\n--- SOURCE TRACE DETAILS ---")
        print(f"Total source traces: {len(sources)}")

        for source in sources:
            print(
                f"Trace ID={source.id} | "
                f"Document ID={source.document_id} | "
                f"Chunk ID={source.chunk_id} | "
                f"Title={source.document_title}"
            )

asyncio.run(main())
