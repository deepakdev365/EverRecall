from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import (
    get_current_user,
    get_memory_service,
    get_provenance_service,
    get_retrieval_service,
    get_sync_reconciler,
    get_versioning_service,
)
from app.database.session import get_db
from app.models.entities import User
from app.provenance.provenance_service import ProvenanceService
from app.retrieval.retrieval_service import RetrievalService
from app.retrieval.sync_reconciler import SyncReconciler
from app.schemas.memory import (
    ConflictResolveRequest,
    MemoryCreateRequest,
    MemoryResponse,
    MemoryRestoreRequest,
    MemorySourceResponse,
    MemoryUpdateRequest,
    MemoryVersionDiffResponse,
    MemoryVersionResponse,
)
from app.schemas.retrieval import (
    MemorySearchRequest,
    MemorySearchResponse,
    SyncReconcileResponse,
)
from app.services.memory_service import MemoryService
from app.versioning.version_service import VersioningService

router = APIRouter(prefix="/memories", tags=["Memories"])


@router.post("", response_model=MemoryResponse, status_code=status.HTTP_201_CREATED)
def create_memory(
    req: MemoryCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: MemoryService = Depends(get_memory_service),
):
    mem = service.create_memory(db, current_user.id, req)
    return MemoryResponse.model_validate(mem)


@router.get("", response_model=list[MemoryResponse])
def list_memories(
    category: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: MemoryService = Depends(get_memory_service),
):
    memories = service.list_memories(
        db,
        user_id=current_user.id,
        category=category,
        status=status_filter,
        search_text=q,
    )
    return [MemoryResponse.model_validate(m) for m in memories]


@router.post("/search", response_model=MemorySearchResponse)
def search_memories(
    req: MemorySearchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    retrieval: RetrievalService = Depends(get_retrieval_service),
):
    return retrieval.search_memories(
        db=db,
        user_id=current_user.id,
        query=req.query,
        top_k=req.top_k or current_user.retrieval_top_k,
        similarity_threshold=(
            req.similarity_threshold
            if req.similarity_threshold is not None
            else current_user.similarity_threshold
        ),
        category=req.category,
        keyword_filter=req.keyword_filter,
        include_superseded=req.include_superseded,
    )


@router.post("/reconcile-sync", response_model=SyncReconcileResponse)
def reconcile_sync(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    reconciler: SyncReconciler = Depends(get_sync_reconciler),
):
    return reconciler.reconcile_user_memories(db, current_user.id)


@router.get("/{memory_id}", response_model=MemoryResponse)
def get_memory(
    memory_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: MemoryService = Depends(get_memory_service),
):
    return MemoryResponse.model_validate(service.get_memory(db, current_user.id, memory_id))


@router.put("/{memory_id}", response_model=MemoryResponse)
def update_memory(
    memory_id: str,
    req: MemoryUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: MemoryService = Depends(get_memory_service),
):
    return MemoryResponse.model_validate(service.update_memory(db, current_user.id, memory_id, req))


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_memory(
    memory_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: MemoryService = Depends(get_memory_service),
):
    service.delete_memory(db, current_user.id, memory_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{memory_id}/versions", response_model=list[MemoryVersionResponse])
def list_versions(
    memory_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    versioning: VersioningService = Depends(get_versioning_service),
):
    versions = versioning.list_versions(db, current_user.id, memory_id)
    return [MemoryVersionResponse.model_validate(v) for v in versions]


@router.get("/{memory_id}/versions/compare", response_model=MemoryVersionDiffResponse)
def compare_versions(
    memory_id: str,
    from_version: int = Query(ge=1),
    to_version: int = Query(ge=1),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    versioning: VersioningService = Depends(get_versioning_service),
):
    return versioning.compare_versions(db, current_user.id, memory_id, from_version, to_version)


@router.get("/{memory_id}/versions/{version_id}", response_model=MemoryVersionResponse)
def get_version(
    memory_id: str,
    version_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    versioning: VersioningService = Depends(get_versioning_service),
):
    v = versioning.get_version(db, current_user.id, memory_id, version_id)
    return MemoryVersionResponse.model_validate(v)


@router.post("/{memory_id}/restore", response_model=MemoryResponse)
def restore_version(
    memory_id: str,
    req: MemoryRestoreRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    versioning: VersioningService = Depends(get_versioning_service),
):
    mem = versioning.restore_version(
        db=db,
        user_id=current_user.id,
        memory_id=memory_id,
        target_version_number=req.target_version_number,
        reason=req.reason,
    )
    return MemoryResponse.model_validate(mem)


@router.get("/{memory_id}/sources", response_model=list[MemorySourceResponse])
def get_sources(
    memory_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    provenance: ProvenanceService = Depends(get_provenance_service),
):
    return provenance.get_memory_sources(db, current_user.id, memory_id)


@router.post("/{memory_id}/resolve-conflict", response_model=MemoryResponse)
def resolve_conflict(
    memory_id: str,
    req: ConflictResolveRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: MemoryService = Depends(get_memory_service),
):
    mem = service.resolve_conflict(db, current_user.id, memory_id, req)
    return MemoryResponse.model_validate(mem)
