import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.language import detect_language
from app.core.dependencies import require_admin, require_customer
from app.db.session import get_db
from app.models import (
    Conversation,
    KnowledgeSourceTrace,
    Lead,
    LeadAdminNote,
    LeadEnquiryDraft,
    Message,
    User,
)
from app.models.lead_status_history import LeadStatusHistory
from app.services.ai_service import generate_ai_response
from app.services.customer_memory_service import (
    delete_all_customer_memories,
    delete_customer_memory,
    get_active_customer_memories,
)
from app.services.email_outbox_service import (
    enqueue_lead_status_email,
)
from app.services.lead_enquiry_service import (
    confirm_enquiry_draft,
    create_enquiry_draft,
)
from app.services.lead_qualification_service import (
    classify_customer_enquiry,
)
from app.tasks.conversation_tasks import (
    process_conversation_context_task,
)

logger = logging.getLogger(__name__)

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
        min_length=1,
        max_length=200,
    )


class ConversationTitleUpdate(BaseModel):
    title: str = Field(
        min_length=1,
        max_length=200,
    )


class MessageInput(BaseModel):
    conversation_id: int
    content: str = Field(min_length=1)


class ConversationMessageInput(BaseModel):
    content: str = Field(min_length=1)


class LeadInput(BaseModel):
    enquiry_type: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=10000)


class LeadEnquiryDraftInput(BaseModel):
    conversation_id: int = Field(gt=0)
    enquiry_type: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=10000)


class AdminLeadStatusUpdate(BaseModel):
    status: str = Field(pattern=r"^(new|contacted|closed)$")


class LeadAdminNoteInput(BaseModel):
    note: str = Field(min_length=1, max_length=5000)


class CustomerMemoryIsolationTestInput(BaseModel):
    customer_a_id: int = Field(gt=0)
    customer_b_id: int = Field(gt=0)


# ==========================================
# COMMON OWNERSHIP CHECK
# ==========================================


async def get_owned_conversation(
    conversation_id: int,
    user_id: int,
    db: AsyncSession,
) -> Conversation:
    conversation = await db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
    )

    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    return conversation


# ==========================================
# COMMON SOURCE TRACE SERIALIZER
# ==========================================


def serialize_source_trace(source: KnowledgeSourceTrace) -> dict:
    return {
        "id": source.id,
        "message_id": source.message_id,
        "document_id": source.document_id,
        "chunk_id": source.chunk_id,
        "document_title": source.document_title,
        "source_type": source.source_type,
        "chunk_index": source.chunk_index,
        "source_page": source.source_page,
        "similarity": source.similarity,
        "semantic_rank": source.semantic_rank,
        "keyword_rank": source.keyword_rank,
        "rrf_score": source.rrf_score,
        "created_at": source.created_at,
    }


# ==========================================
# COMMON MESSAGE CREATION WITH AI
# ==========================================


async def save_customer_message(
    conversation: Conversation,
    content: str,
    current_user: User,
    db: AsyncSession,
):
    if conversation.status != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot send messages to an inactive conversation",
        )

    if not content or not content.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Message content cannot be empty.",
        )

    try:
        ai_response = await generate_ai_response(
            customer_message=content.strip(),
            db=db,
            customer_id=current_user.id,
        )

    except Exception:
        logger.exception(
            "AI response generation failed for conversation_id=%s",
            conversation.id,
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "The AI assistant is temporarily unavailable. Please try again later."
            ),
        ) from None

    customer_message = Message(
        conversation_id=conversation.id,
        sender_user_id=current_user.id,
        sender_type="customer",
        content=content.strip(),
    )

    assistant_content = ai_response.content
    qualification = classify_customer_enquiry(content.strip())

    if qualification.qualifies:
        detected_language = detect_language(content.strip())

        if detected_language == "en":
            enquiry_prompt = (
                "Would you like me to submit this as an enquiry "
                "so the clinic team can contact you? "
                "Reply yes if you would like to proceed."
            )
        else:
            enquiry_prompt = (
                "Gostaria que eu registrasse esta solicitação "
                "para que a equipe da clínica entre em contato "
                "com você? Responda sim se desejar continuar."
            )

        assistant_content = f"{assistant_content.rstrip()}\n\n{enquiry_prompt}"

    assistant_message = Message(
        conversation_id=conversation.id,
        sender_user_id=None,
        sender_type="assistant",
        content=assistant_content,
        llm_provider=ai_response.provider,
        llm_model=ai_response.model,
        prompt_tokens=ai_response.prompt_tokens,
        completion_tokens=ai_response.completion_tokens,
        total_tokens=ai_response.total_tokens,
    )

    conversation.updated_at = datetime.now(timezone.utc)

    db.add(customer_message)
    db.add(assistant_message)

    try:
        await db.flush()

        for source in ai_response.sources:
            source_trace = KnowledgeSourceTrace(
                message_id=assistant_message.id,
                document_id=source.document_id,
                chunk_id=source.chunk_id,
                document_title=source.document_title,
                source_type=source.source_type,
                chunk_index=source.chunk_index,
                source_page=source.source_page,
                similarity=source.similarity,
                semantic_rank=source.semantic_rank,
                keyword_rank=source.keyword_rank,
                rrf_score=source.rrf_score,
            )

            db.add(source_trace)

        await db.commit()

        await db.refresh(customer_message)
        await db.refresh(assistant_message)

    except Exception:
        await db.rollback()

        logger.exception(
            "Message database save failed for conversation_id=%s",
            conversation.id,
        )

        raise

    try:
        process_conversation_context_task.delay(
            conversation_id=conversation.id,
            user_id=current_user.id,
        )

        logger.info(
            "Conversation context task queued. conversation_id=%s",
            conversation.id,
        )

    except Exception:
        logger.exception(
            "Could not queue conversation context task. conversation_id=%s",
            conversation.id,
        )

    return customer_message, assistant_message


# ==========================================
# 1. CREATE CONVERSATION
# ==========================================


@router.post(
    "/conversations/",
    status_code=status.HTTP_201_CREATED,
)
async def create_conversation(
    data: ConversationInput,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    conversation = Conversation(
        user_id=current_user.id,
        title=data.title,
        status="active",
    )

    db.add(conversation)
    await db.commit()
    await db.refresh(conversation)

    return {
        "message": "Conversation created successfully",
        "conversation": {
            "id": conversation.id,
            "user_id": conversation.user_id,
            "title": conversation.title,
            "status": conversation.status,
            "created_at": conversation.created_at,
        },
    }


# ==========================================
# 2. LIST CUSTOMER CONVERSATIONS
# ==========================================


@router.get("/conversations/")
async def list_conversations(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    include_archived: bool = False,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    query = select(Conversation).where(Conversation.user_id == current_user.id)

    if not include_archived:
        query = query.where(Conversation.status != "archived")

    total = await db.scalar(select(func.count()).select_from(query.subquery()))

    result = await db.scalars(
        query.order_by(Conversation.updated_at.desc()).offset(skip).limit(limit)
    )

    conversations = result.all()

    return {
        "total": total or 0,
        "skip": skip,
        "limit": limit,
        "conversations": [
            {
                "id": item.id,
                "title": item.title,
                "status": item.status,
                "created_at": item.created_at,
                "updated_at": item.updated_at,
            }
            for item in conversations
        ],
    }


# ==========================================
# 3. RETRIEVE SINGLE CONVERSATION
# ==========================================


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: int,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    conversation = await get_owned_conversation(
        conversation_id,
        current_user.id,
        db,
    )

    return {
        "id": conversation.id,
        "user_id": conversation.user_id,
        "title": conversation.title,
        "status": conversation.status,
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at,
    }


# ==========================================
# 4. UPDATE CONVERSATION TITLE
# ==========================================


@router.patch("/conversations/{conversation_id}")
async def update_conversation_title(
    conversation_id: int,
    data: ConversationTitleUpdate,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    conversation = await get_owned_conversation(
        conversation_id,
        current_user.id,
        db,
    )

    if conversation.status == "archived":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Archived conversation cannot be updated",
        )

    conversation.title = data.title.strip()
    conversation.updated_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(conversation)

    return {
        "message": "Conversation title updated successfully",
        "id": conversation.id,
        "title": conversation.title,
    }


# ==========================================
# 5. ARCHIVE CONVERSATION
# ==========================================


@router.patch("/conversations/{conversation_id}/archive")
async def archive_conversation(
    conversation_id: int,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    conversation = await get_owned_conversation(
        conversation_id,
        current_user.id,
        db,
    )

    conversation.status = "archived"
    conversation.updated_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(conversation)

    return {
        "message": "Conversation archived successfully",
        "id": conversation.id,
        "status": conversation.status,
    }


# ==========================================
# 6. CREATE MESSAGE - EXISTING API
# ==========================================


@router.post(
    "/messages/",
    status_code=status.HTTP_201_CREATED,
)
async def create_message(
    data: MessageInput,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    conversation = await get_owned_conversation(
        data.conversation_id,
        current_user.id,
        db,
    )

    customer_message, assistant_message = await save_customer_message(
        conversation,
        data.content,
        current_user,
        db,
    )

    return {
        "message": "Message created successfully",
        "customer_message": {
            "id": customer_message.id,
            "content": customer_message.content,
            "sender_type": customer_message.sender_type,
        },
        "assistant_message": {
            "id": assistant_message.id,
            "content": assistant_message.content,
            "sender_type": assistant_message.sender_type,
            "llm_provider": assistant_message.llm_provider,
            "llm_model": assistant_message.llm_model,
            "prompt_tokens": assistant_message.prompt_tokens,
            "completion_tokens": assistant_message.completion_tokens,
            "total_tokens": assistant_message.total_tokens,
        },
    }


# ==========================================
# 7. CREATE MESSAGE - NESTED API
# ==========================================


@router.post(
    "/conversations/{conversation_id}/messages",
    status_code=status.HTTP_201_CREATED,
)
async def create_conversation_message(
    conversation_id: int,
    data: ConversationMessageInput,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    conversation = await get_owned_conversation(
        conversation_id,
        current_user.id,
        db,
    )

    customer_message, assistant_message = await save_customer_message(
        conversation,
        data.content,
        current_user,
        db,
    )

    return {
        "message": "Chat message created successfully",
        "customer_message_id": customer_message.id,
        "assistant_message_id": assistant_message.id,
        "conversation_id": conversation.id,
    }


# ==========================================
# 8. GET MESSAGE HISTORY WITH PAGINATION
# ==========================================


@router.get("/conversations/{conversation_id}/messages")
async def get_message_history(
    conversation_id: int,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    conversation = await get_owned_conversation(
        conversation_id,
        current_user.id,
        db,
    )

    query = select(Message).where(Message.conversation_id == conversation.id)

    total = await db.scalar(select(func.count()).select_from(query.subquery()))

    result = await db.scalars(
        query.order_by(
            Message.created_at.asc(),
            Message.id.asc(),
        )
        .offset(skip)
        .limit(limit)
    )

    messages = result.all()

    return {
        "conversation_id": conversation.id,
        "total": total or 0,
        "skip": skip,
        "limit": limit,
        "messages": [
            {
                "id": item.id,
                "sender_type": item.sender_type,
                "sender_user_id": item.sender_user_id,
                "content": item.content,
                "created_at": item.created_at,
                "llm_provider": item.llm_provider,
                "llm_model": item.llm_model,
                "prompt_tokens": item.prompt_tokens,
                "completion_tokens": item.completion_tokens,
                "total_tokens": item.total_tokens,
            }
            for item in messages
        ],
    }


# ==========================================
# 9. CUSTOMER: CREATE ENQUIRY DRAFT
# ==========================================


@router.post(
    "/leads/drafts",
    status_code=status.HTTP_201_CREATED,
)
async def create_lead_enquiry_draft(
    data: LeadEnquiryDraftInput,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    draft = await create_enquiry_draft(
        db=db,
        user_id=current_user.id,
        conversation_id=data.conversation_id,
        enquiry_type=data.enquiry_type,
        message=data.message,
    )

    return {
        "message": "Enquiry draft created. Customer confirmation required.",
        "draft": {
            "id": draft.id,
            "conversation_id": draft.conversation_id,
            "enquiry_type": draft.enquiry_type,
            "message": draft.message,
            "contact_phone": draft.contact_phone,
            "status": draft.status,
            "expires_at": draft.expires_at,
        },
        "lead_created": False,
    }


# ==========================================
# 10. CUSTOMER: VIEW OWN ENQUIRY DRAFT
# ==========================================


@router.get("/customer/lead-drafts/{draft_id}")
async def get_customer_lead_draft(
    draft_id: int,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    draft = await db.scalar(
        select(LeadEnquiryDraft).where(
            LeadEnquiryDraft.id == draft_id,
            LeadEnquiryDraft.user_id == current_user.id,
        )
    )

    if draft is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Enquiry draft not found.",
        )

    return {
        "message": "Enquiry draft retrieved successfully.",
        "draft": {
            "id": draft.id,
            "conversation_id": draft.conversation_id,
            "enquiry_type": draft.enquiry_type,
            "message": draft.message,
            "contact_phone": draft.contact_phone,
            "status": draft.status,
            "lead_id": draft.lead_id,
            "expires_at": draft.expires_at,
        },
    }


# ==========================================
# 11. CUSTOMER: CONFIRM ENQUIRY DRAFT
# ==========================================


@router.post("/customer/lead-drafts/{draft_id}/confirm")
async def confirm_customer_lead_draft(
    draft_id: int,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    lead, created = await confirm_enquiry_draft(
        db=db,
        draft_id=draft_id,
        user_id=current_user.id,
        return_created=True,
    )

    return {
        "message": (
            "Enquiry confirmed and Lead created successfully."
            if created
            else "Enquiry was already confirmed."
        ),
        "lead": {
            "id": lead.id,
            "user_id": lead.user_id,
            "conversation_id": lead.conversation_id,
            "enquiry_type": lead.enquiry_type,
            "message": lead.message,
            "status": lead.status,
            "is_confirmed": lead.is_confirmed,
            "confirmed_at": lead.confirmed_at,
        },
    }


# ==========================================
# 12. CUSTOMER: VIEW OWN CONFIRMED LEADS
# ==========================================


@router.get("/customer/leads")
async def get_customer_leads(
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    result = await db.scalars(
        select(Lead)
        .where(
            Lead.user_id == current_user.id,
            Lead.is_confirmed.is_(True),
        )
        .order_by(Lead.created_at.desc())
    )

    leads = result.all()

    return {
        "message": "Customer leads retrieved successfully.",
        "total": len(leads),
        "leads": [
            {
                "id": lead.id,
                "conversation_id": lead.conversation_id,
                "enquiry_type": lead.enquiry_type,
                "message": lead.message,
                "status": lead.status,
                "is_confirmed": lead.is_confirmed,
                "confirmed_at": lead.confirmed_at,
                "created_at": lead.created_at,
            }
            for lead in leads
        ],
    }


# ==========================================
# 13. DISABLE OLD DIRECT LEAD CREATION
# ==========================================


@router.post("/leads/")
async def create_lead(
    data: LeadInput,
    current_user: User = Depends(require_customer),
):
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail=(
            "Direct Lead creation is disabled. "
            "Create an enquiry draft and explicitly confirm it."
        ),
    )


# ==========================================
# 14. ADMIN: VIEW ALL CONFIRMED LEADS
# ==========================================


@router.get("/admin/leads/")
async def get_all_leads(
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.scalars(
        select(Lead).where(Lead.is_confirmed.is_(True)).order_by(Lead.created_at.desc())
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


# ==========================================
# 15. ADMIN: UPDATE LEAD STATUS
# ==========================================


@router.patch("/admin/leads/{lead_id}/status")
async def update_admin_lead_status(
    lead_id: int,
    data: AdminLeadStatusUpdate,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    lead = await db.scalar(
        select(Lead)
        .where(
            Lead.id == lead_id,
            Lead.is_confirmed.is_(True),
        )
        .with_for_update()
    )

    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Confirmed lead not found",
        )

    previous_status = lead.status

    if previous_status == data.status:
        return {
            "message": "Lead status is already set to this value",
            "lead_id": lead.id,
            "status": lead.status,
            "status_changed": False,
        }

    history = LeadStatusHistory(
        lead_id=lead.id,
        admin_user_id=current_admin.id,
        previous_status=previous_status,
        new_status=data.status,
    )

    lead.status = data.status
    db.add(history)

    try:
        # Generate history.id before creating the outbox idempotency key.
        await db.flush()

        # Add the customer email event to the same DB transaction.
        await enqueue_lead_status_email(
            db=db,
            lead=lead,
            history=history,
        )

        await db.commit()
        await db.refresh(lead)
        await db.refresh(history)

    except Exception:
        await db.rollback()

        logger.exception(
            "Lead status update and email outbox creation failed for lead_id=%s",
            lead_id,
        )

        raise

    return {
        "message": "Lead status updated successfully",
        "lead_id": lead.id,
        "previous_status": previous_status,
        "new_status": lead.status,
        "status_changed": True,
        "history_id": history.id,
        "updated_by_admin_id": current_admin.id,
    }


# ==========================================
# 16. ADMIN: VIEW LEAD STATUS HISTORY
# ==========================================


@router.get("/admin/leads/{lead_id}/history")
async def get_admin_lead_status_history(
    lead_id: int,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    lead = await db.scalar(
        select(Lead).where(
            Lead.id == lead_id,
            Lead.is_confirmed.is_(True),
        )
    )

    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Confirmed lead not found",
        )

    result = await db.scalars(
        select(LeadStatusHistory)
        .where(LeadStatusHistory.lead_id == lead_id)
        .order_by(
            LeadStatusHistory.created_at.desc(),
            LeadStatusHistory.id.desc(),
        )
    )

    history_records = result.all()

    return {
        "message": "Lead status history retrieved successfully",
        "lead_id": lead_id,
        "total": len(history_records),
        "history": [
            {
                "id": record.id,
                "previous_status": record.previous_status,
                "new_status": record.new_status,
                "admin_user_id": record.admin_user_id,
                "created_at": record.created_at,
            }
            for record in history_records
        ],
    }


# ==========================================
# 17. ADMIN: CREATE LEAD INTERNAL NOTE
# ==========================================


@router.post(
    "/admin/leads/{lead_id}/notes",
    status_code=status.HTTP_201_CREATED,
)
async def create_admin_lead_note(
    lead_id: int,
    data: LeadAdminNoteInput,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    note_text = data.note.strip()

    if not note_text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Internal note cannot be empty.",
        )

    lead = await db.scalar(
        select(Lead).where(
            Lead.id == lead_id,
            Lead.is_confirmed.is_(True),
        )
    )

    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Confirmed lead not found",
        )

    admin_note = LeadAdminNote(
        lead_id=lead.id,
        admin_user_id=current_admin.id,
        note=note_text,
    )

    try:
        db.add(admin_note)
        await db.commit()
        await db.refresh(admin_note)

    except Exception:
        await db.rollback()

        logger.exception(
            "Lead internal note creation failed for lead_id=%s",
            lead_id,
        )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to create lead internal note",
        ) from None

    return {
        "message": "Lead internal note created successfully",
        "note": {
            "id": admin_note.id,
            "lead_id": admin_note.lead_id,
            "admin_user_id": admin_note.admin_user_id,
            "note": admin_note.note,
            "created_at": admin_note.created_at,
        },
    }


# ==========================================
# 18. ADMIN: VIEW LEAD INTERNAL NOTES
# ==========================================


@router.get("/admin/leads/{lead_id}/notes")
async def get_admin_lead_notes(
    lead_id: int,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    lead = await db.scalar(
        select(Lead).where(
            Lead.id == lead_id,
            Lead.is_confirmed.is_(True),
        )
    )

    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Confirmed lead not found",
        )

    result = await db.scalars(
        select(LeadAdminNote)
        .where(LeadAdminNote.lead_id == lead_id)
        .order_by(
            LeadAdminNote.created_at.desc(),
            LeadAdminNote.id.desc(),
        )
    )

    notes = result.all()

    return {
        "message": "Lead internal notes retrieved successfully",
        "lead_id": lead_id,
        "total": len(notes),
        "notes": [
            {
                "id": note.id,
                "admin_user_id": note.admin_user_id,
                "note": note.note,
                "created_at": note.created_at,
            }
            for note in notes
        ],
    }


# ==========================================
# 19. ADMIN: MESSAGE SOURCE TRACEABILITY
# ==========================================


@router.get("/admin/messages/")
async def get_all_messages(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    total = await db.scalar(select(func.count()).select_from(Message))

    result = await db.scalars(
        select(Message)
        .order_by(
            Message.created_at.desc(),
            Message.id.desc(),
        )
        .offset(skip)
        .limit(limit)
    )

    messages = result.all()

    return {
        "message": "Messages retrieved successfully",
        "total": total or 0,
        "skip": skip,
        "limit": limit,
        "messages": [
            {
                "id": item.id,
                "conversation_id": item.conversation_id,
                "sender_type": item.sender_type,
                "sender_user_id": item.sender_user_id,
                "content": item.content,
                "created_at": item.created_at,
            }
            for item in messages
        ],
    }


# ==========================================
# 20. ADMIN: CONVERSATION SOURCE TRACEABILITY
# ==========================================


@router.get("/admin/conversations/{conversation_id}/sources")
async def get_conversation_sources(
    conversation_id: int,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    conversation = await db.scalar(
        select(Conversation).where(Conversation.id == conversation_id)
    )

    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    result = await db.scalars(
        select(KnowledgeSourceTrace)
        .join(
            Message,
            KnowledgeSourceTrace.message_id == Message.id,
        )
        .where(Message.conversation_id == conversation_id)
        .order_by(
            KnowledgeSourceTrace.created_at.asc(),
            KnowledgeSourceTrace.id.asc(),
        )
    )

    sources = result.all()

    return {
        "message": "Conversation sources retrieved successfully",
        "conversation_id": conversation.id,
        "conversation_title": conversation.title,
        "total": len(sources),
        "sources": [serialize_source_trace(source) for source in sources],
    }


# ==========================================
# 21. CUSTOMER: VIEW OWN ACTIVE MEMORIES
# ==========================================


@router.get("/customer/memories")
async def get_customer_memories(
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    memories = await get_active_customer_memories(
        db=db,
        user_id=current_user.id,
    )

    return {
        "message": "Customer memories retrieved successfully",
        "total": len(memories),
        "memories": [
            {
                "id": memory.id,
                "category": memory.category,
                "content": memory.content,
                "source_conversation_id": memory.source_conversation_id,
                "created_at": memory.created_at,
                "updated_at": memory.updated_at,
                "expires_at": memory.expires_at,
            }
            for memory in memories
        ],
    }


# ==========================================
# 22. CUSTOMER: DELETE ONE OWN MEMORY
# ==========================================


@router.delete("/customer/memories/{memory_id}")
async def remove_customer_memory(
    memory_id: int,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    deleted = await delete_customer_memory(
        db=db,
        user_id=current_user.id,
        memory_id=memory_id,
    )

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer memory not found",
        )

    await db.commit()

    return {
        "message": "Customer memory deleted successfully",
        "memory_id": memory_id,
    }


# ==========================================
# 23. CUSTOMER: DELETE ALL OWN MEMORIES
# ==========================================


@router.delete("/customer/memories")
async def remove_all_customer_memories(
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    deleted_count = await delete_all_customer_memories(
        db=db,
        user_id=current_user.id,
    )

    await db.commit()

    return {
        "message": "Customer memories deleted successfully",
        "deleted_count": deleted_count,
    }


# ==========================================
# 24. ADMIN: CUSTOMER MEMORY ISOLATION TEST
# ==========================================


@router.post("/admin/customer-memory/isolation-test")
async def test_customer_memory_isolation(
    data: CustomerMemoryIsolationTestInput,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    if data.customer_a_id == data.customer_b_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Customer A and Customer B must be different users",
        )

    customer_a_exists = await db.scalar(
        select(User.id).where(User.id == data.customer_a_id)
    )

    customer_b_exists = await db.scalar(
        select(User.id).where(User.id == data.customer_b_id)
    )

    if customer_a_exists is None or customer_b_exists is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="One or both customers were not found",
        )

    customer_a_memories = await get_active_customer_memories(
        db=db,
        user_id=data.customer_a_id,
    )

    customer_b_memories = await get_active_customer_memories(
        db=db,
        user_id=data.customer_b_id,
    )

    customer_a_isolated = all(
        memory.user_id == data.customer_a_id for memory in customer_a_memories
    )

    customer_b_isolated = all(
        memory.user_id == data.customer_b_id for memory in customer_b_memories
    )

    checks_passed = customer_a_isolated and customer_b_isolated

    return {
        "message": "Customer memory isolation test completed",
        "overall_status": "PASS" if checks_passed else "FAIL",
        "checks": {
            "customer_a_memory_ownership": ("PASS" if customer_a_isolated else "FAIL"),
            "customer_b_memory_ownership": ("PASS" if customer_b_isolated else "FAIL"),
            "cross_customer_memory_exposure": ("PASS" if checks_passed else "FAIL"),
        },
        "tested_customers": {
            "customer_a_id": data.customer_a_id,
            "customer_b_id": data.customer_b_id,
        },
        "active_memory_counts": {
            "customer_a": len(customer_a_memories),
            "customer_b": len(customer_b_memories),
        },
        "memory_content_exposed": False,
    }
