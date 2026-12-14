from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_chat_service, get_current_user
from app.core.exceptions import NotFoundError
from app.database.session import get_db
from app.models.entities import User
from app.repositories.retrieval_log_repo import RetrievalLogRepository
from app.schemas.retrieval import ChatRequest, ChatResponse, RetrievalLogResponse
from app.services.chat_service import ChatService

router = APIRouter(tags=["AI Chat & Retrieval"])


@router.post("/chat", response_model=ChatResponse)
def chat(
    req: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: ChatService = Depends(get_chat_service),
):
    return service.handle_chat(db, current_user, req)


@router.get("/retrieval-logs", response_model=list[RetrievalLogResponse])
def list_retrieval_logs(
    conversation_id: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    logs = RetrievalLogRepository(db).list_for_user(
        current_user.id,
        conversation_id=conversation_id,
        limit=limit,
    )
    return [RetrievalLogResponse.model_validate(log) for log in logs]


@router.get("/retrieval-logs/{log_id}", response_model=RetrievalLogResponse)
def get_retrieval_log(
    log_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    log = RetrievalLogRepository(db).get_by_id_for_user(log_id, current_user.id)
    if not log:
        raise NotFoundError("Retrieval log")
    return RetrievalLogResponse.model_validate(log)
