from fastapi import APIRouter, Depends

from app.api.deps import get_provider_registry
from app.core.config import get_settings
from app.llm.registry import ProviderRegistry
from app.schemas.comparison import ProviderInfoResponse, ProvidersListResponse

router = APIRouter(prefix="/providers", tags=["LLM Providers"])


@router.get("", response_model=ProvidersListResponse)
def list_providers(registry: ProviderRegistry = Depends(get_provider_registry)):
    settings = get_settings()
    descriptors = registry.list_providers()
    return ProvidersListResponse(
        default_provider=settings.default_llm_provider,
        providers=[
            ProviderInfoResponse(
                id=p.id,
                display_name=p.display_name,
                configured=p.configured,
                default_model=p.default_model,
                models=p.models,
                unavailable_reason=p.unavailable_reason,
            )
            for p in descriptors
        ],
    )
