from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.entities import Conversation, Message


class ConversationRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, user_id: str, title: str) -> Conversation:
        conv = Conversation(user_id=user_id, title=title.strip() or "New Conversation")
        self.db.add(conv)
        self.db.flush()
        return conv

    def get_by_id_for_user(self, conversation_id: str, user_id: str) -> Conversation | None:
        return self.db.scalar(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.user_id == user_id,
            )
        )

    def list_for_user(self, user_id: str, limit: int = 50, offset: int = 0) -> list[Conversation]:
        stmt = (
            select(Conversation)
            .where(Conversation.user_id == user_id)
            .order_by(Conversation.updated_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())

    def count_messages(self, conversation_id: str) -> int:
        val = self.db.scalar(
            select(func.count(Message.id)).where(Message.conversation_id == conversation_id)
        )
        return int(val or 0)

    def delete(self, conversation: Conversation) -> None:
        self.db.delete(conversation)
        self.db.flush()

    def add_message(
        self,
        conversation_id: str,
        user_id: str,
        role: str,
        content: str,
        token_count: int = 0,
    ) -> Message:
        msg = Message(
            conversation_id=conversation_id,
            user_id=user_id,
            role=role,
            content=content,
            token_count=token_count,
        )
        self.db.add(msg)
        self.db.flush()
        return msg

    def list_messages(self, conversation_id: str, user_id: str) -> list[Message]:
        stmt = (
            select(Message)
            .where(Message.conversation_id == conversation_id, Message.user_id == user_id)
            .order_by(Message.created_at.asc())
        )
        return list(self.db.scalars(stmt).all())

    def count_for_user(self, user_id: str) -> int:
        val = self.db.scalar(select(func.count(Conversation.id)).where(Conversation.user_id == user_id))
        return int(val or 0)
