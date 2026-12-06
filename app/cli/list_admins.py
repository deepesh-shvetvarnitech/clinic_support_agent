import asyncio

from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.models import User


async def list_admins():
    async with AsyncSessionLocal() as db:
        result = await db.scalars(
            select(User).where(User.role == "admin")
        )

        admins = result.all()

        if not admins:
            print("No admin account found.")
            return

        print("\n=== Existing Admin Accounts ===")

        for admin in admins:
            print(f"Admin ID: {admin.id}")
            print(f"Email: {admin.email}")
            print(f"Active: {admin.is_active}")
            print(f"Verified: {admin.is_verified}")
            print("-----------------------------")


if __name__ == "__main__":
    asyncio.run(list_admins())