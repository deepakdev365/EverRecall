from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ConflictError, ForbiddenError
from app.core.security import create_access_token, hash_password, verify_password
from app.llm.base import BaseLLMProvider
from app.models.entities import User
from app.repositories.memory_repo import MemoryRepository
from app.repositories.user_repo import UserRepository
from app.schemas.auth import (
    SystemConfigStatusResponse,
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
    UserSettingsUpdateRequest,
)


class AuthService:
    """User registration, authentication, and account configuration."""

    def register(self, db: Session, req: UserRegisterRequest) -> TokenResponse:
        repo = UserRepository(db)
        if repo.get_by_email(req.email):
            raise ConflictError("An account with this email already exists")

        user = repo.create(
            email=req.email,
            full_name=req.full_name,
            hashed_password=hash_password(req.password),
        )
        db.commit()
        db.refresh(user)
        token = create_access_token(subject=user.id, extra_claims={"email": user.email})
        return TokenResponse(access_token=token, user=UserResponse.model_validate(user))

    def login(self, db: Session, req: UserLoginRequest) -> TokenResponse:
        repo = UserRepository(db)
        user = repo.get_by_email(req.email)
        if not user or not verify_password(req.password, user.hashed_password):
            raise ForbiddenError("Invalid email or password")
        if not user.is_active:
            raise ForbiddenError("User account is inactive")

        token = create_access_token(subject=user.id, extra_claims={"email": user.email})
        return TokenResponse(access_token=token, user=UserResponse.model_validate(user))

    def update_settings(
        self, db: Session, user: User, req: UserSettingsUpdateRequest
    ) -> UserResponse:
        if req.full_name is not None:
            user.full_name = req.full_name.strip()
        if req.retrieval_top_k is not None:
            user.retrieval_top_k = req.retrieval_top_k
        if req.similarity_threshold is not None:
            user.similarity_threshold = req.similarity_threshold
        if req.max_context_tokens is not None:
            user.max_context_tokens = req.max_context_tokens
        if req.auto_extract_memories is not None:
            user.auto_extract_memories = req.auto_extract_memories

        repo = UserRepository(db)
        repo.update(user)
        db.commit()
        db.refresh(user)
        return UserResponse.model_validate(user)

    def get_system_status(
        self, db: Session, user: User, llm_provider: BaseLLMProvider
    ) -> SystemConfigStatusResponse:
        settings = get_settings()
        mem_repo = MemoryRepository(db)
        sync_stats = mem_repo.sync_status_counts(user.id)
        return SystemConfigStatusResponse(
            llm_provider=llm_provider.provider_name,
            llm_model=settings.groq_model,
            llm_configured=llm_provider.is_configured,
            embedding_model=settings.embedding_model_name,
            vector_store="ChromaDB (persistent)",
            database_engine="MySQL 8.0 (SQLAlchemy + Alembic)",
            vector_sync_stats=sync_stats,
        )
