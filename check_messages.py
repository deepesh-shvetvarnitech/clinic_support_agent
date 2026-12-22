import asyncio
from sqlalchemy import select
from app.db.session import AsyncSessionLocal
from app.models.message import Message

async def main():
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Message)
            .order_by(Message.id.desc())
            .limit(20)
        )

        messages = result.scalars().all()

        print("\n===== LATEST MESSAGES =====")

        for msg in messages:
            print({
                "message_id": msg.id,
                "conversation_id": msg.conversation_id,
                "sender_type": msg.sender_type,
                "content": msg.content[:100],
            })

asyncio.run(main())
