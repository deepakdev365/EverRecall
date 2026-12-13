from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_analytics_service, get_current_user
from app.database.session import get_db
from app.models.entities import User
from app.schemas.analytics import DashboardAnalyticsResponse, TokenUsageAnalyticsResponse
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/dashboard", response_model=DashboardAnalyticsResponse)
def get_dashboard_analytics(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: AnalyticsService = Depends(get_analytics_service),
):
    return service.get_dashboard(db, current_user.id)


@router.get("/token-usage", response_model=TokenUsageAnalyticsResponse)
def get_token_usage_analytics(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: AnalyticsService = Depends(get_analytics_service),
):
    return service.get_token_usage(db, current_user.id)
