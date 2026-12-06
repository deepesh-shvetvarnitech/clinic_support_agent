
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import require_admin, require_customer
from app.db.session import get_db
from app.models import Conversation, Lead, Message, User


router = APIRouter(
    prefix="/api/v1",
    tags=["Database Operations"],
)


# ==========================================
# REQUEST SCHEMAS
# ==========================================

class ConversationInput(BaseModel):
    title: str = Field(
        default="New conversation",
        max_length=200,
    )


class MessageInput(BaseModel):
    conversation_id: int
    content: str = Field(min_length=1)


class LeadInput(BaseModel):
    enquiry_type: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1)


# ==========================================
# 1. CREATE CUSTOMER CONVERSATION
# ==========================================

@router.post("/conversations/", status_code=status.HTTP_201_CREATED)
async def create_conversation(
    data: ConversationInput,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    conversation = Conversation(
        user_id=current_user.id,
        title=data.title,
    )

    db.add(conversation)
    await db.commit()
    await db.refresh(conversation)

    return {
        "message": "Conversation created successfully",
        "id": conversation.id,
        "user_id": current_user.id,
    }


# ==========================================
# 2. CREATE MESSAGE IN OWN CONVERSATION
# ==========================================

@router.post("/messages/", status_code=status.HTTP_201_CREATED)
async def create_message(
    data: MessageInput,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    conversation = await db.scalar(
        select(Conversation).where(
            Conversation.id == data.conversation_id,
            Conversation.user_id == current_user.id,
        )
    )

    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    message = Message(
        conversation_id=conversation.id,
        sender_user_id=current_user.id,
        sender_type="customer",
        content=data.content,
    )

    db.add(message)
    await db.commit()
    await db.refresh(message)

    return {
        "message": "Message created successfully",
        "id": message.id,
        "conversation_id": conversation.id,
    }


# ==========================================
# 3. CREATE CUSTOMER LEAD
# ==========================================

@router.post("/leads/", status_code=status.HTTP_201_CREATED)
async def create_lead(
    data: LeadInput,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    lead = Lead(
        user_id=current_user.id,
        enquiry_type=data.enquiry_type,
        message=data.message,
    )

    db.add(lead)
    await db.commit()
    await db.refresh(lead)

    return {
        "message": "Lead created successfully",
        "id": lead.id,
        "user_id": current_user.id,
    }


# ==========================================
# 4. ADMIN-ONLY: VIEW ALL LEADS
# ==========================================

@router.get("/admin/leads/")
async def get_all_leads(
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.scalars(
        select(Lead).order_by(Lead.created_at.desc())
    )

    leads = result.all()

    return {
        "message": "Leads retrieved successfully",
        "total": len(leads),
        "leads": [
            {
                "id": lead.id,
                "user_id": lead.user_id,
                "enquiry_type": lead.enquiry_type,
                "message": lead.message,
                "status": lead.status,
                "is_confirmed": lead.is_confirmed,
            }
            for lead in leads
        ],
    }
