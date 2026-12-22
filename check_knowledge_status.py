import asyncio
from dotenv import dotenv_values
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

config = dotenv_values(".env")
raw_url = config.get("DATABASE_URL")

if not raw_url:
    raise RuntimeError("DATABASE_URL .env file mein nahi mila.")

database_url = make_url(raw_url).set(host="localhost")

engine = create_async_engine(database_url)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

async def main():
    try:
        async with SessionLocal() as db:
            result = await db.execute(
                text("""
                    SELECT id, status, approved_at
                    FROM knowledge_documents
                    WHERE id = 8
                """)
            )
            print("\nDOCUMENT:")
            print(result.fetchone())

            result = await db.execute(
                text("""
                    SELECT id, status
                    FROM knowledge_chunks
                    WHERE document_id = 8
                    ORDER BY id
                """)
            )
            chunks = result.fetchall()

            print("\nCHUNK COUNT:", len(chunks))
            for chunk in chunks:
                print(chunk)
    finally:
        await engine.dispose()

asyncio.run(main())
