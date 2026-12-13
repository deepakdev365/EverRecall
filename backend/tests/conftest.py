import os
import shutil
import tempfile
from pathlib import Path
from typing import Generator

# Configure isolated SQLite test database and Chroma directory BEFORE importing app modules
TEST_TEMP_DIR = tempfile.mkdtemp(prefix="everrecall_test_")
TEST_DB_PATH = Path(TEST_TEMP_DIR) / "everrecall_test.db"
TEST_CHROMA_DIR = str(Path(TEST_TEMP_DIR) / "chroma")

os.environ["SQLITE_PATH"] = str(TEST_DB_PATH)
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["CHROMA_PERSIST_DIRECTORY"] = TEST_CHROMA_DIR
os.environ["RATE_LIMIT_REQUESTS_PER_MINUTE"] = "1000"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.api.deps import get_llm  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.exceptions import ExternalServiceError  # noqa: E402
from app.core.rate_limit import rate_limiter  # noqa: E402
from app.database.session import Base, SessionLocal, engine  # noqa: E402
from app.llm.base import BaseLLMProvider, LLMCompletionResult, LLMMessage  # noqa: E402
from app.llm.token_counter import count_messages_tokens, count_tokens  # noqa: E402
from app.main import app  # noqa: E402
from app.retrieval.vector_store import VectorStore  # noqa: E402

get_settings.cache_clear()


class MockLLMProvider(BaseLLMProvider):
    """Deterministic programmable LLM provider for automated POC testing."""

    def __init__(self, provider_id: str = "mock-groq") -> None:
        self._provider_id = provider_id
        self.fail_mode: bool = False
        self.extraction_payload: str = (
            '{"memories": ['
            '{"category": "education", "content": "The user is a Computer Science student", "importance": 0.9, "confidence": 0.95}, '
            '{"category": "learning", "content": "The user is learning Java", "importance": 0.85, "confidence": 0.9}'
            "]}"
        )
        self.conflict_payload: str = (
            '{"relationship": "update", "reason": "User switched programming language", '
            '"confidence": 0.9, "merged_content": "The user switched from Java to Python"}'
        )
        self.chat_response: str = "Based on your stored memories, you are learning Java."
        self.calls: list[dict] = []

    @property
    def provider_name(self) -> str:
        return self._provider_id

    @property
    def default_model(self) -> str:
        return "mock-model"

    @property
    def is_configured(self) -> bool:
        return True

    def complete(
        self,
        messages: list[LLMMessage],
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1024,
        json_mode: bool = False,
    ) -> LLMCompletionResult:
        self.calls.append({"model": model, "messages": messages})
        if self.fail_mode:
            raise ExternalServiceError("Simulated LLM API outage")

        sys_prompt = messages[0].content if messages else ""
        if "memory extraction engine" in sys_prompt:
            content = self.extraction_payload
        elif "conflict & evolution analyzer" in sys_prompt:
            content = self.conflict_payload
        else:
            content = self.chat_response

        payload = [{"role": m.role, "content": m.content} for m in messages]
        p_tok = count_messages_tokens(payload)
        c_tok = count_tokens(content)
        return LLMCompletionResult(
            content=content,
            model=model or "llama-3.1-8b-instant",
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            total_tokens=p_tok + c_tok,
            provider=self.provider_name,
            usage_source="provider_api",
            estimated_cost_usd=0.0001,
            latency_ms=12.5,
        )


@pytest.fixture(scope="session", autouse=True)
def setup_test_database() -> Generator[None, None, None]:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    VectorStore._clients.clear()
    shutil.rmtree(Path(TEST_TEMP_DIR), ignore_errors=True)


@pytest.fixture(autouse=True)
def reset_state() -> Generator[None, None, None]:
    rate_limiter.reset()
    yield
    with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())


@pytest.fixture()
def db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def mock_llm() -> MockLLMProvider:
    return MockLLMProvider()


@pytest.fixture()
def client(mock_llm: MockLLMProvider) -> Generator[TestClient, None, None]:
    app.dependency_overrides[get_llm] = lambda: mock_llm
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
