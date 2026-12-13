"""Empirical local benchmark for EverRecall embedding, retrieval, and token reduction.

Runs against real SentenceTransformer (all-MiniLM-L6-v2), ChromaDB, MySQL 8,
and tiktoken cl100k_base tokenization with a deterministic mocked LLM reply so no paid
API call is needed for reproducible latency & token-budget measurements.
"""

import os
import statistics
import tempfile
import time
import shutil
from pathlib import Path

TEMP_CHROMA = tempfile.mkdtemp(prefix="everrecall_bench_")
os.environ["MYSQL_DATABASE"] = "everrecall_test"
os.environ["CHROMA_PERSIST_DIRECTORY"] = TEMP_CHROMA
os.environ["JWT_SECRET_KEY"] = "benchmark-secret-key-0123456789abcdef"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.api.deps import get_llm  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.database.session import Base, engine  # noqa: E402
from app.llm.base import BaseLLMProvider, LLMCompletionResult, LLMMessage  # noqa: E402
from app.main import app  # noqa: E402
from app.retrieval.embeddings import EmbeddingService  # noqa: E402
from app.retrieval.vector_store import VectorStore  # noqa: E402

get_settings.cache_clear()


class BenchMockLLM(BaseLLMProvider):
    @property
    def provider_name(self) -> str:
        return "bench-mock"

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
        sys_prompt = messages[0].content if messages else ""
        if "memory extraction engine" in sys_prompt:
            content = '{"memories": []}'
        else:
            content = "You are building EverRecall with FastAPI, MySQL 8, and React."
        return LLMCompletionResult(
            content=content,
            model="llama-3.1-8b-instant",
            prompt_tokens=0,  # forces tiktoken calculation in ChatService
            completion_tokens=0,
            total_tokens=0,
            provider=self.provider_name,
        )


def run_benchmark() -> None:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    app.dependency_overrides[get_llm] = lambda: BenchMockLLM()

    try:
        emb_service = EmbeddingService()
        # Warm up model load
        t0 = time.perf_counter()
        emb_service.embed_text("Warmup sentence for model load.")
        cold_load_ms = round((time.perf_counter() - t0) * 1000, 2)

        # Single embedding latency over 10 runs
        embed_latencies = []
        for idx in range(10):
            s = time.perf_counter()
            emb_service.embed_text(f"The user is building EverRecall module {idx} in Python and TypeScript.")
            embed_latencies.append((time.perf_counter() - s) * 1000)

        with TestClient(app) as client:
            reg = client.post(
                "/api/auth/register",
                json={"email": "bench@everrecall.dev", "full_name": "Bench User", "password": "Password123!"},
            )
            headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

            # Seed 20 realistic memories
            seed_memories = [
                ("education", "The user is a final-year Computer Science student."),
                ("project", "The user is building EverRecall for LTTS TECHgium."),
                ("skill", "The user knows Python, FastAPI, SQLAlchemy, and TypeScript."),
                ("learning", "The user is studying semantic vector indexing with ChromaDB."),
                ("preference", "The user prefers clean minimal SaaS interfaces without visual clutter."),
                ("decision", "The team chose MySQL 8 as the primary relational source of truth."),
                ("goal", "The user aims to reduce LLM prompt bloat across long conversations."),
                ("fact", "The backend uses Sentence Transformers all-MiniLM-L6-v2 locally."),
                ("skill", "The user has experience configuring Alembic database migrations."),
                ("project", "EverRecall supports immutable memory version control and restore."),
            ]
            for idx in range(10):
                seed_memories.append(("fact", f"Historical sprint note #{idx}: milestone verification completed."))

            for cat, content in seed_memories:
                client.post(
                    "/api/memories",
                    headers=headers,
                    json={"category": cat, "content": content, "importance": 0.8},
                )

            # Create conversation with 20 historical turns (~40 messages)
            conv_id = client.post("/api/conversations", headers=headers, json={"title": "Bench Session"}).json()["id"]
            for turn in range(20):
                client.post(
                    f"/api/conversations/{conv_id}/messages",
                    headers=headers,
                    json={
                        "role": "user",
                        "content": (
                            f"Turn {turn}: Can you review how module {turn} integrates with our MySQL schema, "
                            "ChromaDB vector indexing, and React TypeScript dashboard components?"
                        ),
                    },
                )
                client.post(
                    f"/api/conversations/{conv_id}/messages",
                    headers=headers,
                    json={
                        "role": "assistant",
                        "content": (
                            f"Turn {turn} response: Module {turn} uses clean repository abstractions, "
                            "Pydantic validation, and structured error handling to maintain reliability."
                        ),
                    },
                )

            # Run 5 chat queries & collect retrieval + token comparison metrics
            queries = [
                "What project am I building for TECHgium?",
                "Which database is the primary source of truth in EverRecall?",
                "What embedding model does the backend use?",
                "What are my programming skills?",
                "What is my UI design preference?",
            ]
            ret_latencies = []
            e2e_latencies = []
            baseline_tokens = []
            everrecall_tokens = []
            reductions = []

            for q in queries:
                res = client.post(
                    "/api/chat",
                    headers=headers,
                    json={"conversation_id": conv_id, "message": q, "extract_memories": False},
                ).json()
                tc = res["token_comparison"]
                ret_latencies.append(tc["retrieval_latency_ms"])
                e2e_latencies.append(tc["total_latency_ms"])
                baseline_tokens.append(tc["baseline_input_tokens"])
                everrecall_tokens.append(tc["everrecall_input_tokens"])
                reductions.append(tc["token_reduction_pct"])

            print("=== EVERRECALL LOCAL BENCHMARK RESULTS ===")
            print(f"Embedding cold model load (ms): {cold_load_ms}")
            print(f"Embedding warm latency median (ms): {round(statistics.median(embed_latencies), 2)}")
            print(f"Embedding warm latency mean (ms): {round(statistics.mean(embed_latencies), 2)}")
            print(f"Retrieval latency median (ms): {round(statistics.median(ret_latencies), 2)}")
            print(f"Retrieval latency mean (ms): {round(statistics.mean(ret_latencies), 2)}")
            print(f"End-to-end chat (mocked LLM) mean (ms): {round(statistics.mean(e2e_latencies), 2)}")
            print(f"Baseline Approach A avg input tokens (20 turns): {round(statistics.mean(baseline_tokens), 2)}")
            print(f"EverRecall Approach B avg input tokens (top_k=5): {round(statistics.mean(everrecall_tokens), 2)}")
            print(f"Avg Token Reduction (%): {round(statistics.mean(reductions), 2)}%")
    finally:
        app.dependency_overrides.clear()
        with engine.begin() as conn:
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            for table in reversed(Base.metadata.sorted_tables):
                conn.execute(text(f"TRUNCATE TABLE `{table.name}`"))
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
        VectorStore._clients.clear()
        shutil.rmtree(Path(TEMP_CHROMA), ignore_errors=True)


if __name__ == "__main__":
    run_benchmark()
