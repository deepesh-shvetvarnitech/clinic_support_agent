
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models import User, Conversation, Message, Lead

router = APIRouter(prefix="/api/v1", tags=["Database Operations"])


# 1. Create Customer
class UserInput(BaseModel):
    email: EmailStr
    password: str
    full_name: str


@router.post("/users/")
async def create_user(data: UserInput, db: AsyncSession = Depends(get_db)):
    existing = await db.scalar(select(User).where(User.email == str(data.email)))

    if existing:
        raise HTTPException(status_code=409, detail="Email already exists")

    from pwdlib import PasswordHash

    user = User(
        email=str(data.email),
        password_hash=PasswordHash.recommended().hash(data.password),
        full_name=data.full_name,
        role="customer",
    )

    db.add(user)
    await db.commit()
    await db.refresh(user)

    return {"message": "User created", "id": user.id, "email": user.email}


# 2. Create Conversation
class ConversationInput(BaseModel):
    user_id: int
    title: str = "New conversation"


@router.post("/conversations/")
async def create_conversation(
    data: ConversationInput, db: AsyncSession = Depends(get_db)
):
    user = await db.get(User, data.user_id)

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    conversation = Conversation(user_id=data.user_id, title=data.title)

    db.add(conversation)
    await db.commit()
    await db.refresh(conversation)

    return {"message": "Conversation created", "id": conversation.id}


# 3. Create Message
class MessageInput(BaseModel):
    conversation_id: int
    sender_type: str
    content: str
    sender_user_id: int | None = None


@router.post("/messages/")
async def create_message(data: MessageInput, db: AsyncSession = Depends(get_db)):
    conversation = await db.get(Conversation, data.conversation_id)

    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")

    message = Message(**data.model_dump())

    db.add(message)
    await db.commit()
    await db.refresh(message)

    return {"message": "Message created", "id": message.id}


# 4. Create Lead
class LeadInput(BaseModel):
    user_id: int
    enquiry_type: str
    message: str


@router.post("/leads/")
async def create_lead(data: LeadInput, db: AsyncSession = Depends(get_db)):
    user = await db.get(User, data.user_id)

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    lead = Lead(**data.model_dump())

    db.add(lead)
    await db.commit()
    await db.refresh(lead)

    return {"message": "Lead created", "id": lead.id}
