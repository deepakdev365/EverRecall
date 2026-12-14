from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import chat, comparisons, conversations, memories, providers
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.core.rate_limit import rate_limit_dependency
from app.database.session import Base, check_database_health, engine
from app.retrieval.embeddings import get_embedding_service
from app.retrieval.vector_store import get_vector_store

settings = get_settings()
configure_logging(settings.log_level)
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if engine.dialect.name == "sqlite":
        Base.metadata.create_all(bind=engine)
    try:
        load_ms = get_embedding_service().preload()
        logger.info("Embedding model preloaded at startup in %.1f ms", load_ms)
    except Exception as exc:
        logger.warning("Embedding preload skipped at startup: %s", exc)
    yield


app = FastAPI(
    title="EverRecall POC API",
    description="Single-user local POC for persistent AI memory, multi-LLM support, and token comparison.",
    version="0.2.0-poc",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": {"message": "Internal server error", "code": "internal_error"}},
    )


@app.get("/health", tags=["Health"])
def health_check():
    db_ok, db_err = check_database_health()
    vec_ok, vec_count, vec_err = get_vector_store().health_check()
    overall = "healthy" if (db_ok and vec_ok) else "degraded"
    db_type = "sqlite" if settings.database_url.startswith("sqlite") else "mysql"
    return {
        "status": overall,
        "mode": "single_user_poc",
        "app": settings.app_name,
        "database": {"engine": db_type, "connected": db_ok, "error": db_err},
        "chromadb": {"connected": vec_ok, "vector_count": vec_count, "error": vec_err},
        "embedding_model": settings.embedding_model_name,
        "providers": {
            "groq": {"configured": settings.groq_configured, "default_model": settings.groq_model},
            "gemini": {"configured": settings.gemini_configured, "default_model": settings.gemini_model},
            "openai": {"configured": settings.openai_configured, "default_model": settings.openai_model},
        },
    }


api_dependencies = [Depends(rate_limit_dependency)]
app.include_router(providers.router, prefix=settings.api_prefix, dependencies=api_dependencies)
app.include_router(conversations.router, prefix=settings.api_prefix, dependencies=api_dependencies)
app.include_router(memories.router, prefix=settings.api_prefix, dependencies=api_dependencies)
app.include_router(chat.router, prefix=settings.api_prefix, dependencies=api_dependencies)
app.include_router(comparisons.router, prefix=settings.api_prefix, dependencies=api_dependencies)
