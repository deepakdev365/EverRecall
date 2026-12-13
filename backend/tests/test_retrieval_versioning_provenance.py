from fastapi.testclient import TestClient

from app.retrieval.embeddings import EmbeddingService


def test_embedding_generation_and_semantic_retrieval(client: TestClient):
    # Embedding model produces normalized 384-d vectors
    emb = EmbeddingService().embed_text("The user is learning Python programming.")
    assert len(emb) == 384

    # Create memories without auth headers (single-user POC)
    m_py = client.post(
        "/api/memories",
        json={"category": "learning", "content": "The user is learning Python for backend APIs", "importance": 0.9},
    ).json()
    assert m_py["embedding_status"] == "synced"

    client.post(
        "/api/memories",
        json={"category": "preference", "content": "The user prefers dark roast espresso", "importance": 0.5},
    )

    # Test 5: Semantic retrieval matches Python memory even with different wording
    res = client.post(
        "/api/memories/search",
        json={"query": "Which coding language am I studying?", "top_k": 3, "similarity_threshold": 0.25},
    )
    assert res.status_code == 200
    hits = res.json()["results"]
    assert len(hits) >= 1
    assert hits[0]["memory_id"] == m_py["id"]
    assert hits[0]["vector_similarity"] >= 0.25

    # Irrelevant query with high threshold returns empty accepted results
    irrelevant = client.post(
        "/api/memories/search",
        json={"query": "Quantum entanglement in superconductors", "top_k": 3, "similarity_threshold": 0.65},
    )
    assert irrelevant.status_code == 200
    assert irrelevant.json()["results"] == []


def test_versioning_comparison_restore_provenance_and_deletion(client: TestClient):
    # Create v1
    mem = client.post(
        "/api/memories",
        json={"category": "learning", "content": "The user is learning Java", "importance": 0.8},
    ).json()
    mem_id = mem["id"]

    # Update -> v2
    updated = client.put(
        f"/api/memories/{mem_id}",
        json={"content": "The user switched to Python", "change_reason": "Language switch"},
    )
    assert updated.status_code == 200
    assert updated.json()["current_version"] == 2

    # Compare v1 vs v2
    diff = client.get(
        f"/api/memories/{mem_id}/versions/compare",
        params={"from_version": 1, "to_version": 2},
    )
    assert diff.status_code == 200
    assert diff.json()["content_changed"] is True

    # Restore v1 -> creates v3 (never deletes history!)
    restored = client.post(
        f"/api/memories/{mem_id}/restore",
        json={"target_version_number": 1, "reason": "Reverting back to Java"},
    )
    assert restored.status_code == 200
    assert restored.json()["current_version"] == 3
    assert restored.json()["content"] == "The user is learning Java"

    versions = client.get(f"/api/memories/{mem_id}/versions").json()
    assert [v["version_number"] for v in versions] == [3, 2, 1]

    # Provenance endpoint returns source metadata
    sources = client.get(f"/api/memories/{mem_id}/sources")
    assert sources.status_code == 200
    assert len(sources.json()) >= 1

    # Deletion prevents memory from reappearing in semantic search
    del_res = client.delete(f"/api/memories/{mem_id}")
    assert del_res.status_code == 204
    search_after_del = client.post(
        "/api/memories/search",
        json={"query": "Java programming", "similarity_threshold": 0.1},
    ).json()
    assert all(r["memory_id"] != mem_id for r in search_after_del["results"])
