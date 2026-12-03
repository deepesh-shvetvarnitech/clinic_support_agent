import asyncio
from getpass import getpass

from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal
from app.models import (
    AdminNote,
    Conversation,
    KnowledgeDocument,
    Lead,
    Message,
    User,
)

password_hash = PasswordHash.recommended()


async def get_or_create_user(
    session: AsyncSession,
    email: str,
    full_name: str,
    role: str,
) -> User:
    result = await session.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if user:
        if user.role != role:
            raise ValueError(f"{email} already exists with a different role.")

        print(f"Existing user: {email}")
        return user

    password = getpass(f"Enter development password for {email}: ")

    if not password:
        raise ValueError("Password cannot be empty.")

    user = User(
        email=email,
        password_hash=password_hash.hash(password),
        full_name=full_name,
        role=role,
        is_active=True,
        is_verified=True,
    )

    session.add(user)
    await session.flush()

    print(f"Created user: {email}")
    return user


async def main() -> None:
    async with AsyncSessionLocal() as session:
        async with session.begin():
            # 1. Admin aur customer users
            admin = await get_or_create_user(
                session,
                "admin@example.com",
                "Development Admin",
                "admin",
            )

            customer = await get_or_create_user(
                session,
                "customer@example.com",
                "Development Customer",
                "customer",
            )

            # 2. Customer conversation
            result = await session.execute(
                select(Conversation).where(
                    Conversation.user_id == customer.id,
                    Conversation.title == "Welcome Conversation",
                )
            )
            conversation = result.scalar_one_or_none()

            if conversation is None:
                conversation = Conversation(
                    user_id=customer.id,
                    title="Welcome Conversation",
                    status="active",
                )
                session.add(conversation)
                await session.flush()
                print("Created conversation.")
            else:
                print("Existing conversation found.")

            # 3. Sample message
            result = await session.execute(
                select(Message).where(
                    Message.conversation_id == conversation.id,
                    Message.content == "Hello, I need information about the clinic.",
                )
            )
            message = result.scalar_one_or_none()

            if message is None:
                session.add(
                    Message(
                        conversation_id=conversation.id,
                        sender_user_id=customer.id,
                        sender_type="customer",
                        content="Hello, I need information about the clinic.",
                    )
                )
                print("Created sample message.")
            else:
                print("Existing message found.")

            # 4. Sample confirmed lead
            lead_message = "I would like more information about the clinic's services."

            result = await session.execute(
                select(Lead).where(
                    Lead.user_id == customer.id,
                    Lead.message == lead_message,
                )
            )
            lead = result.scalar_one_or_none()

            if lead is None:
                from datetime import datetime, timezone

                session.add(
                    Lead(
                        user_id=customer.id,
                        enquiry_type="general",
                        message=lead_message,
                        is_confirmed=True,
                        confirmed_at=datetime.now(timezone.utc),
                        status="new",
                    )
                )
                print("Created sample confirmed lead.")
            else:
                print("Existing lead found.")

            # 5. Sample knowledge document
            document_title = "Development Clinic Welcome Guide"

            result = await session.execute(
                select(KnowledgeDocument).where(
                    KnowledgeDocument.title == document_title,
                    KnowledgeDocument.uploaded_by_user_id == admin.id,
                )
            )
            document = result.scalar_one_or_none()

            if document is None:
                session.add(
                    KnowledgeDocument(
                        title=document_title,
                        source_type="markdown",
                        source_uri="seed://clinic-welcome-guide.md",
                        content_text=(
                            "# Clinic Welcome Guide\n\n"
                            "Welcome to our clinic support platform. "
                            "Customers can contact the clinic for general "
                            "information and service enquiries. "
                            "The platform does not provide medical diagnosis "
                            "or medical advice."
                        ),
                        status="pending",
                        uploaded_by_user_id=admin.id,
                    )
                )
                print("Created pending knowledge document.")
            else:
                print("Existing knowledge document found.")

            # 6. Internal admin note
            note_text = "Development seed: customer conversation created."

            result = await session.execute(
                select(AdminNote).where(
                    AdminNote.conversation_id == conversation.id,
                    AdminNote.admin_user_id == admin.id,
                    AdminNote.note == note_text,
                )
            )
            note = result.scalar_one_or_none()

            if note is None:
                session.add(
                    AdminNote(
                        conversation_id=conversation.id,
                        admin_user_id=admin.id,
                        note=note_text,
                    )
                )
                print("Created internal admin note.")
            else:
                print("Existing admin note found.")

        print("\nDevelopment seed completed successfully.")


if __name__ == "__main__":
    asyncio.run(main())
