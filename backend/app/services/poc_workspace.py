from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import User


def ensure_poc_user(db: Session) -> User:
    """Return the single local POC workspace user, creating it on first run."""
    settings = get_settings()
    user = db.scalar(select(User).where(User.id == settings.poc_user_id))
    if user is None:
        user = db.scalar(select(User).where(User.email == settings.poc_user_email))
    if user is not None:
        return user

    user = User(
        id=settings.poc_user_id,
        email=settings.poc_user_email,
        full_name=settings.poc_user_name,
        hashed_password="poc-single-user-local-mode",
        is_active=True,
        retrieval_top_k=settings.default_top_k,
        similarity_threshold=settings.default_similarity_threshold,
        max_context_tokens=settings.default_max_context_tokens,
        auto_extract_memories=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user
