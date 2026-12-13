from datetime import datetime

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models.entities import MemorySource
from app.repositories.conversation_repo import ConversationRepository
from app.repositories.memory_repo import MemoryRepository
from app.schemas.memory import MemorySourceResponse


class ProvenanceService:
    """Maintains source traceability from memories and versions back to messages."""

    def record_source(
        self,
        db: Session,
        memory_id: str,
        version_id: str | None,
        user_id: str,
        conversation_id: str | None = None,
        message_id: str | None = None,
        source_excerpt: str | None = None,
        source_timestamp: datetime | None = None,
    ) -> MemorySource:
        repo = MemoryRepository(db)
        return repo.add_source(
            memory_id=memory_id,
            version_id=version_id,
            user_id=user_id,
            conversation_id=conversation_id,
            message_id=message_id,
            source_excerpt=source_excerpt[:1000] if source_excerpt else None,
            source_timestamp=source_timestamp,
        )

    def get_memory_sources(
        self, db: Session, user_id: str, memory_id: str
    ) -> list[MemorySourceResponse]:
        mem_repo = MemoryRepository(db)
        conv_repo = ConversationRepository(db)

        memory = mem_repo.get_by_id_for_user(memory_id, user_id)
        if not memory:
            raise NotFoundError("Memory")

        sources = mem_repo.list_sources(memory.id)
        conv_titles: dict[str, str] = {}
        responses: list[MemorySourceResponse] = []
        for src in sources:
            conv_title = None
            if src.conversation_id:
                if src.conversation_id not in conv_titles:
                    conv = conv_repo.get_by_id_for_user(src.conversation_id, user_id)
                    conv_titles[src.conversation_id] = conv.title if conv else "Deleted conversation"
                conv_title = conv_titles[src.conversation_id]

            responses.append(
                MemorySourceResponse(
                    id=src.id,
                    memory_id=src.memory_id,
                    version_id=src.version_id,
                    conversation_id=src.conversation_id,
                    conversation_title=conv_title,
                    message_id=src.message_id,
                    source_excerpt=src.source_excerpt,
                    source_timestamp=src.source_timestamp,
                    extraction_timestamp=src.extraction_timestamp,
                )
            )
        return responses
