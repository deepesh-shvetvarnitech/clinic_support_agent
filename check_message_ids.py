import asyncio
from sqlalchemy import select
from app.db.session import AsyncSessionLocal
from app.models import Message

async def main():
    async with AsyncSessionLocal() as db:
        result = await db.scalars(
            select(Message)
            .order_by(Message.id.desc())
            .limit(20)
        )

        for msg in result.all():
            print(
                f"Message ID={msg.id} | "
                f"Conversation ID={msg.conversation_id} | "
                f"Sender={msg.sender_type}"
            )

asyncio.run(main())
