from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.llm.token_counter import count_tokens
from app.repositories.conversation_repo import ConversationRepository
from app.schemas.conversation import (
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationResponse,
    MessageCreateRequest,
    MessageResponse,
)


class ConversationService:
    """Conversation and message lifecycle with strict user isolation."""

    def create_conversation(
        self, db: Session, user_id: str, req: ConversationCreateRequest
    ) -> ConversationResponse:
        repo = ConversationRepository(db)
        conv = repo.create(user_id=user_id, title=req.title)
        db.commit()
        db.refresh(conv)
        return ConversationResponse(
            id=conv.id,
            user_id=conv.user_id,
            title=conv.title,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
            message_count=0,
        )

    def list_conversations(self, db: Session, user_id: str) -> list[ConversationResponse]:
        repo = ConversationRepository(db)
        convs = repo.list_for_user(user_id)
        return [
            ConversationResponse(
                id=c.id,
                user_id=c.user_id,
                title=c.title,
                created_at=c.created_at,
                updated_at=c.updated_at,
                message_count=repo.count_messages(c.id),
            )
            for c in convs
        ]

    def get_conversation_detail(
        self, db: Session, user_id: str, conversation_id: str
    ) -> ConversationDetailResponse:
        repo = ConversationRepository(db)
        conv = repo.get_by_id_for_user(conversation_id, user_id)
        if not conv:
            raise NotFoundError("Conversation")
        msgs = repo.list_messages(conv.id, user_id)
        return ConversationDetailResponse(
            id=conv.id,
            user_id=conv.user_id,
            title=conv.title,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
            message_count=len(msgs),
            messages=[MessageResponse.model_validate(m) for m in msgs],
        )

    def delete_conversation(self, db: Session, user_id: str, conversation_id: str) -> None:
        repo = ConversationRepository(db)
        conv = repo.get_by_id_for_user(conversation_id, user_id)
        if not conv:
            raise NotFoundError("Conversation")
        repo.delete(conv)
        db.commit()

    def add_message(
        self, db: Session, user_id: str, conversation_id: str, req: MessageCreateRequest
    ) -> MessageResponse:
        repo = ConversationRepository(db)
        conv = repo.get_by_id_for_user(conversation_id, user_id)
        if not conv:
            raise NotFoundError("Conversation")
        msg = repo.add_message(
            conversation_id=conv.id,
            user_id=user_id,
            role=req.role,
            content=req.content,
            token_count=count_tokens(req.content),
        )
        # Auto-title if still default
        if conv.title == "New Conversation" and req.role == "user":
            conv.title = req.content.strip()[:60] or "New Conversation"
            db.add(conv)
        db.commit()
        db.refresh(msg)
        return MessageResponse.model_validate(msg)

    def list_messages(self, db: Session, user_id: str, conversation_id: str) -> list[MessageResponse]:
        repo = ConversationRepository(db)
        conv = repo.get_by_id_for_user(conversation_id, user_id)
        if not conv:
            raise NotFoundError("Conversation")
        msgs = repo.list_messages(conv.id, user_id)
        return [MessageResponse.model_validate(m) for m in msgs]
