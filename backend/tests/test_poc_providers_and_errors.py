from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.api.deps import get_llm
from app.core.exceptions import BadRequestError
from app.llm.base import LLMMessage
from app.llm.gemini_provider import GeminiLLMProvider
from app.llm.groq_provider import GroqLLMProvider
from app.llm.openai_provider import OpenAILLMProvider
from app.llm.registry import ProviderRegistry
from app.main import app
from tests.conftest import MockLLMProvider


def test_providers_endpoint_hides_secrets_and_reports_availability(client: TestClient):
    res = client.get("/api/providers")
    assert res.status_code == 200
    data = res.json()
    ids = [p["id"] for p in data["providers"]]
    assert ids == ["groq", "gemini", "openai"]
    for p in data["providers"]:
        assert "api_key" not in p
        assert len(p["models"]) >= 1


def test_gemini_and_openai_and_groq_adapters_unit():
    # Groq adapter with mocked SDK response
    with patch("app.llm.groq_provider.Groq") as mock_groq_cls:
        mock_client = MagicMock()
        mock_groq_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = SimpleNamespace(
            model="llama-3.1-8b-instant",
            choices=[SimpleNamespace(message=SimpleNamespace(content="Groq reply"))],
            usage=SimpleNamespace(prompt_tokens=45, completion_tokens=10, total_tokens=55),
        )
        groq_p = GroqLLMProvider(api_key="gsk_test_fake_1234567890")
        out = groq_p.complete([LLMMessage(role="user", content="Hello")])
        assert out.provider == "groq"
        assert out.prompt_tokens == 45
        assert out.usage_source == "provider_api"

    # Gemini adapter with mocked google-genai response
    with patch("app.llm.gemini_provider.genai.Client") as mock_genai_cls:
        mock_client = MagicMock()
        mock_genai_cls.return_value = mock_client
        mock_client.models.generate_content.return_value = SimpleNamespace(
            text="Gemini reply",
            usage_metadata=SimpleNamespace(
                prompt_token_count=38, candidates_token_count=12, total_token_count=50
            ),
        )
        gem_p = GeminiLLMProvider(api_key="AIzaFakeKeyForTesting1234567890")
        out = gem_p.complete(
            [LLMMessage(role="system", content="Sys"), LLMMessage(role="user", content="Hi")]
        )
        assert out.provider == "gemini"
        assert out.prompt_tokens == 38
        assert out.completion_tokens == 12
        assert out.usage_source == "provider_api"

    # OpenAI adapter with mocked openai response
    with patch("app.llm.openai_provider.OpenAI") as mock_openai_cls:
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = SimpleNamespace(
            model="gpt-4o-mini",
            choices=[SimpleNamespace(message=SimpleNamespace(content="OpenAI reply"))],
            usage=SimpleNamespace(prompt_tokens=42, completion_tokens=8, total_tokens=50),
        )
        oa_p = OpenAILLMProvider(api_key="sk-test-fake-openai-key-1234567890")
        out = oa_p.complete([LLMMessage(role="user", content="Hello")])
        assert out.provider == "openai"
        assert out.prompt_tokens == 42
        assert out.usage_source == "provider_api"


def test_provider_switching_preserves_memories_and_error_handling(
    client: TestClient, mock_llm: MockLLMProvider
):
    # Save memory while using Groq mock
    client.post(
        "/api/memories",
        json={"category": "project", "content": "The user is building EverRecall POC", "importance": 0.9},
    )

    # Switch to Gemini mock without changing memory database
    gemini_mock = MockLLMProvider(provider_id="gemini")
    gemini_mock.chat_response = "Gemini confirms you are building EverRecall POC."
    app.dependency_overrides[get_llm] = lambda: gemini_mock

    res = client.post(
        "/api/chat",
        json={
            "provider": "gemini",
            "model": "gemini-2.5-flash",
            "message": "What project am I building?",
            "extract_memories": False,
            "similarity_threshold": 0.2,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["llm_provider"] == "gemini"
    assert any("EverRecall POC" in m["content"] for m in body["retrieved_memories"])

    # Test 9: Invalid provider rejected with 400
    bad_prov = client.post(
        "/api/chat",
        json={"provider": "unknown_provider", "message": "Hello"},
    )
    assert bad_prov.status_code == 400

    # Test 9: Missing credentials on real registry returns 503 cleanly
    app.dependency_overrides.clear()
    unconfigured = client.post(
        "/api/chat",
        json={"provider": "openai", "message": "Hello"},
    )
    assert unconfigured.status_code == 503

    # Test 9: Simulated LLM failure returns 503 cleanly
    app.dependency_overrides[get_llm] = lambda: mock_llm
    mock_llm.fail_mode = True
    failed = client.post("/api/chat", json={"message": "Tell me about my projects."})
    assert failed.status_code == 503

    # Direct registry validation check
    try:
        ProviderRegistry().resolve("nonexistent")
        assert False, "Expected BadRequestError"
    except BadRequestError:
        pass
