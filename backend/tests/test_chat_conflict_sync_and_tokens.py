from fastapi.testclient import TestClient

from app.api.deps import get_sync_reconciler
from app.main import app
from app.models.entities import Memory
from app.retrieval.embeddings import get_embedding_service
from app.retrieval.sync_reconciler import SyncReconciler
from app.retrieval.vector_store import get_vector_store
from tests.conftest import MockLLMProvider


def test_cross_conversation_extraction_update_and_recall(
    client: TestClient, mock_llm: MockLLMProvider
):
    # Test 1: Memory extraction from Conversation 1
    mock_llm.extraction_payload = (
        '{"memories": ['
        '{"category": "education", "content": "The user is a Computer Science student", "importance": 0.9, "confidence": 0.95}, '
        '{"category": "learning", "content": "The user is learning Java", "importance": 0.85, "confidence": 0.9}'
        "]}"
    )
    c1 = client.post(
        "/api/chat",
        json={"message": "I am a computer science student and currently learning Java."},
    )
    assert c1.status_code == 200
    assert len(c1.json()["extracted_memories"]) == 2

    # Test 3: Cross-conversation retrieval (start brand new conversation, no conversation_id)
    mock_llm.extraction_payload = '{"memories": []}'
    mock_llm.chat_response = "You are learning Java."
    c2 = client.post(
        "/api/chat",
        json={"message": "Which programming language am I learning?", "similarity_threshold": 0.2},
    )
    assert c2.status_code == 200
    d2 = c2.json()
    assert d2["conversation_id"] != c1.json()["conversation_id"]
    assert any("Java" in m["content"] for m in d2["retrieved_memories"])
    assert "Java" in d2["reconstructed_context"]

    # Test 4: Memory update ("switched from Java to Python")
    mock_llm.extraction_payload = (
        '{"memories": [{"category": "learning", "content": "The user has switched from Java to Python", '
        '"importance": 0.9, "confidence": 0.95}]}'
    )
    mock_llm.conflict_payload = (
        '{"relationship": "update", "reason": "User switched from Java to Python", '
        '"confidence": 0.92, "merged_content": "The user switched from Java to Python"}'
    )
    c3 = client.post(
        "/api/chat",
        json={"message": "I have switched from Java to Python."},
    )
    assert c3.status_code == 200

    # Verify updated memory is active at v2 and recalled in Conversation 4
    mems = client.get("/api/memories", params={"category": "learning"}).json()
    assert len(mems) == 1
    assert mems[0]["current_version"] == 2
    assert "Python" in mems[0]["content"]

    mock_llm.extraction_payload = '{"memories": []}'
    c4 = client.post(
        "/api/chat",
        json={"message": "Which language am I using now?", "similarity_threshold": 0.2},
    )
    assert c4.status_code == 200
    assert any("Python" in m["content"] for m in c4.json()["retrieved_memories"])


def test_uncertain_conflict_requires_user_confirmation(client: TestClient, mock_llm: MockLLMProvider):
    client.post(
        "/api/memories",
        json={"category": "project", "content": "The user works on Project Alpha in React", "importance": 0.8},
    )

    mock_llm.extraction_payload = (
        '{"memories": [{"category": "project", "content": "The user works on Project Alpha in Angular", '
        '"importance": 0.85, "confidence": 0.8}]}'
    )
    mock_llm.conflict_payload = (
        '{"relationship": "contradiction", "reason": "Framework conflict: React vs Angular", '
        '"confidence": 0.65, "merged_content": null}'
    )

    res = client.post(
        "/api/chat",
        json={"message": "Today I am working on Project Alpha in Angular."},
    )
    assert res.status_code == 200
    pending = res.json()["pending_conflicts"]
    assert len(pending) == 1
    pending_id = pending[0]["id"]
    assert pending[0]["status"] == "pending_confirmation"

    resolved = client.post(
        f"/api/memories/{pending_id}/resolve-conflict",
        json={"action": "confirm_update", "reason": "Confirmed framework migration"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["current_version"] == 2
    assert "Angular" in resolved.json()["content"]


def test_vector_sync_failure_and_reconciliation(client: TestClient, db_session):
    class FailingVectorStore:
        def upsert_memory(self, **kwargs):
            raise RuntimeError("Simulated ChromaDB disk write error")

        def delete_memory(self, memory_id: str):
            raise RuntimeError("Simulated ChromaDB delete error")

    failing_reconciler = SyncReconciler(
        embedding_service=get_embedding_service(),
        vector_store=FailingVectorStore(),  # type: ignore[arg-type]
    )
    app.dependency_overrides[get_sync_reconciler] = lambda: failing_reconciler

    created = client.post(
        "/api/memories",
        json={"category": "fact", "content": "MySQL remains source of truth during vector outage", "importance": 0.8},
    )
    assert created.status_code == 201
    mem = created.json()
    assert mem["embedding_status"] == "failed"

    app.dependency_overrides[get_sync_reconciler] = lambda: SyncReconciler(
        embedding_service=get_embedding_service(),
        vector_store=get_vector_store(),
    )
    rec = client.post("/api/memories/reconcile-sync")
    assert rec.status_code == 200
    assert rec.json()["reindexed_count"] == 1
    assert rec.json()["failed_count"] == 0

    db_session.expire_all()
    refreshed = db_session.get(Memory, mem["id"])
    assert refreshed is not None
    assert refreshed.embedding_status == "synced"
