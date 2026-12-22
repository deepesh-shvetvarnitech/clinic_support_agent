import asyncio
from getpass import getpass

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select, text

from app.core.security import hash_password
from app.db.session import AsyncSessionLocal
from app.models import User


async def create_admin_account() -> None:
    print("\n=== Create Admin Account ===\n")

    email = input("Admin email: ").strip().lower()
    full_name = input("Admin full name: ").strip()

    try:
        email = str(TypeAdapter(EmailStr).validate_python(email))
    except ValidationError:
        print("Error: Please enter a valid email address.")
        return

    if not full_name:
        print("Error: Full name is required.")
        return

    password = getpass("Admin password: ")
    confirm_password = getpass("Confirm password: ")

    if len(password) < 12:
        print("Error: Password must contain at least 12 characters.")
        return

    if password != confirm_password:
        print("Error: Passwords do not match.")
        return

    async with AsyncSessionLocal() as db:
        async with db.begin():
            # Prevent simultaneous admin creation conflicts.
            await db.execute(text("SELECT pg_advisory_xact_lock(726381920)"))

            existing_user = await db.scalar(select(User).where(User.email == email))

            if existing_user:
                print("Error: This email is already registered.")
                return

            admin = User(
                email=email,
                password_hash=hash_password(password),
                full_name=full_name,
                role="admin",
                is_active=True,
                is_verified=True,
            )

            db.add(admin)
            await db.flush()

            admin_id = admin.id

    print("\nAdmin created successfully!")
    print(f"Admin ID: {admin_id}")
    print(f"Admin email: {email}")
    print("Role: admin")
    print("Active: True")
    print("Verified: True")


if __name__ == "__main__":
    asyncio.run(create_admin_account())
