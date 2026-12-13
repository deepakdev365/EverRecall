from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_auth_service, get_current_user, get_llm
from app.database.session import get_db
from app.llm.base import BaseLLMProvider
from app.models.entities import User
from app.schemas.auth import (
    SystemConfigStatusResponse,
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
    UserSettingsUpdateRequest,
)
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    req: UserRegisterRequest,
    db: Session = Depends(get_db),
    service: AuthService = Depends(get_auth_service),
):
    return service.register(db, req)


@router.post("/login", response_model=TokenResponse)
def login(
    req: UserLoginRequest,
    db: Session = Depends(get_db),
    service: AuthService = Depends(get_auth_service),
):
    return service.login(db, req)


@router.get("/me", response_model=UserResponse)
def me(current_user: User = Depends(get_current_user)):
    return UserResponse.model_validate(current_user)


@router.put("/settings", response_model=UserResponse)
def update_settings(
    req: UserSettingsUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: AuthService = Depends(get_auth_service),
):
    return service.update_settings(db, current_user, req)


@router.get("/system-status", response_model=SystemConfigStatusResponse)
def system_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    llm: BaseLLMProvider = Depends(get_llm),
    service: AuthService = Depends(get_auth_service),
):
    return service.get_system_status(db, current_user, llm)
