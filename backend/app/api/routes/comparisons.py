from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_comparison_service, get_current_user
from app.database.session import get_db
from app.models.entities import User
from app.schemas.comparison import (
    ComparisonRunRequest,
    ComparisonRunResponse,
    ReproduciblePresetResponse,
)
from app.services.comparison_service import ComparisonService

router = APIRouter(prefix="/comparisons", tags=["Token Comparison"])


@router.get("/presets", response_model=list[ReproduciblePresetResponse])
def list_presets(service: ComparisonService = Depends(get_comparison_service)):
    return service.list_presets()


@router.post("/presets/{preset_id}/seed")
def seed_preset_memories(
    preset_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: ComparisonService = Depends(get_comparison_service),
):
    return service.seed_preset_memories(db, current_user, preset_id)


@router.post("/run", response_model=ComparisonRunResponse, status_code=status.HTTP_201_CREATED)
def run_comparison(
    req: ComparisonRunRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: ComparisonService = Depends(get_comparison_service),
):
    run = service.run_comparison(db, current_user, req)
    return ComparisonRunResponse.model_validate(run)


@router.get("", response_model=list[ComparisonRunResponse])
def list_comparisons(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: ComparisonService = Depends(get_comparison_service),
):
    runs = service.list_runs(db, current_user.id)
    return [ComparisonRunResponse.model_validate(r) for r in runs]


@router.delete("/{run_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_comparison(
    run_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: ComparisonService = Depends(get_comparison_service),
):
    service.delete_run(db, current_user.id, run_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
