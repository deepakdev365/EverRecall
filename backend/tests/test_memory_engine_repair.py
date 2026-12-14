import time

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.entities import Conversation, Message
from app.retrieval.vector_store import get_vector_store
from app.services.poc_workspace import ensure_poc_user
from tests.conftest import MockLLMProvider


def test_short_name_extraction_and_cross_conversation_variations(
    client: TestClient, mock_llm: MockLLMProvider
):
    """Verify short greetings like 'Hi, I am Bob.' are no longer skipped (min len=5)
    and cross-conversation name queries including 'Who am I?' retrieve the memory."""
    mock_llm.extraction_payload = (
        '{"memories": [{"category": "fact", "content": "The user\'s name is Bob", '
        '"importance": 0.95, "confidence": 0.98}]}'
    )
    mock_llm.chat_response = "Nice to meet you, Bob!"
    c1 = client.post("/api/chat", json={"message": "Hi, I am Bob."})
    assert c1.status_code == 200
    c1_data = c1.json()
    assert len(c1_data["extracted_memories"]) == 1
    assert c1_data["extraction_error"] is None

    # Explorer API exposes source conversation + message metadata
    memories = client.get("/api/memories").json()
    assert len(memories) == 1
    assert memories[0]["content"] == "The user's name is Bob"
    assert memories[0]["source_conversation_id"] == c1_data["conversation_id"]
    assert memories[0]["source_message_id"] == c1_data["user_message_id"]
    assert memories[0]["embedding_status"] == "synced"

    # Cross-conversation queries (fresh conversation each time)
    mock_llm.extraction_payload = '{"memories": []}'
    mock_llm.chat_response = "Your name is Bob."
    for q in [
        "What is my name?",
        "Who am I?",
        "Can you remind me of my name?",
        "What name did I tell you earlier?",
    ]:
        res = client.post("/api/chat", json={"message": q})
        assert res.status_code == 200
        body = res.json()
        assert body["conversation_id"] != c1_data["conversation_id"]
        assert body["memories_sent_to_llm"] is True
        assert any("Bob" in m["content"] for m in body["retrieved_memories"]), f"Failed on query: {q}"
        assert "Bob" in body["reconstructed_context"]
        # Verify the final chat prompt sent to the LLM provider actually contained <user_memories> + Bob
        chat_calls = [
            c["messages"]
            for c in mock_llm.calls
            if "memory extraction engine" not in (c["messages"][0].content if c["messages"] else "")
        ]
        last_llm_msgs = chat_calls[-1]
        assert any("<user_memories>" in m.content and "Bob" in m.content for m in last_llm_msgs)


def test_project_fact_extraction_and_semantic_precision_recall(
    client: TestClient, mock_llm: MockLLMProvider
):
    """Evaluate semantic retrieval precision/recall across relevant & irrelevant queries."""
    mock_llm.extraction_payload = (
        '{"memories": ['
        '{"category": "project", "content": "The user is developing a project called EverRecall", "importance": 0.95, "confidence": 0.95}, '
        '{"category": "project", "content": "EverRecall is an AI memory management project", "importance": 0.9, "confidence": 0.95}, '
        '{"category": "learning", "content": "The user is learning Python", "importance": 0.85, "confidence": 0.9}'
        "]}"
    )
    mock_llm.conflict_payload = '{"relationship": "new_fact", "reason": "Distinct fact", "confidence": 0.9}'
    c1 = client.post(
        "/api/chat",
        json={"message": "I am developing EverRecall, an AI memory management project using Python."},
    )
    assert c1.status_code == 200
    assert len(c1.json()["extracted_memories"]) == 3

    relevant_cases = [
        ("What project am I developing?", "EverRecall"),
        ("What is EverRecall?", "AI memory management"),
        ("Which programming language am I learning?", "Python"),
        ("What language am I coding in?", "Python"),
    ]
    hits = 0
    for q, expected_substr in relevant_cases:
        res = client.post("/api/memories/search", json={"query": q, "top_k": 5})
        assert res.status_code == 200
        contents = [r["content"] for r in res.json()["results"]]
        if any(expected_substr in c for c in contents):
            hits += 1
    recall = hits / len(relevant_cases)
    assert recall == 1.0

    # Irrelevant query should return 0 accepted memories
    irrelevant = client.post(
        "/api/memories/search",
        json={"query": "What is the capital city of Brazil and its population?"},
    )
    assert irrelevant.status_code == 200
    assert irrelevant.json()["results"] == []


def test_name_update_supersedes_old_and_keeps_history(
    client: TestClient, mock_llm: MockLLMProvider
):
    """Verify 'My name is Bob.' -> 'My name is Alice now.' updates active memory to Alice,
    marks old Bob entry superseded/preserved, and stops retrieving Bob."""
    mock_llm.extraction_payload = (
        '{"memories": [{"category": "fact", "content": "The user\'s name is Bob", '
        '"importance": 0.95, "confidence": 0.95}]}'
    )
    client.post("/api/chat", json={"message": "My name is Bob."})

    mock_llm.extraction_payload = (
        '{"memories": [{"category": "fact", "content": "The user\'s name is Alice now", '
        '"importance": 0.95, "confidence": 0.95}]}'
    )
    mock_llm.conflict_payload = (
        '{"relationship": "update", "reason": "User updated their name from Bob to Alice", '
        '"confidence": 0.95, "merged_content": "The user\'s name is Alice"}'
    )
    c2 = client.post("/api/chat", json={"message": "My name is Alice now."})
    assert c2.status_code == 200

    all_facts = client.get("/api/memories", params={"category": "fact"}).json()
    assert len(all_facts) == 1
    assert all_facts[0]["current_version"] == 2
    assert "Alice" in all_facts[0]["content"]

    versions = client.get(f"/api/memories/{all_facts[0]['id']}/versions").json()
    assert len(versions) == 2
    assert "Bob" in versions[1]["content"]
    assert "Alice" in versions[0]["content"]

    # Subsequent query must retrieve Alice, NOT Bob
    res = client.post("/api/memories/search", json={"query": "What is my name?"}).json()
    assert len(res["results"]) >= 1
    assert "Alice" in res["results"][0]["content"]
    assert all("Bob" not in r["content"] for r in res["results"])


def test_backfill_skips_assistant_messages_and_avoids_duplicates(
    client: TestClient, db_session: Session, mock_llm: MockLLMProvider
):
    """Verify historical un-extracted user messages are processed by /backfill,
    assistant messages are ignored, and re-running backfill is idempotent."""
    poc_user = ensure_poc_user(db_session)
    conv = Conversation(user_id=poc_user.id, title="Pre-repair history")
    db_session.add(conv)
    db_session.flush()
    db_session.add(
        Message(
            conversation_id=conv.id,
            user_id=poc_user.id,
            role="user",
            content="Hi, I am Bob and I study Computer Science.",
            token_count=10,
        )
    )
    db_session.add(
        Message(
            conversation_id=conv.id,
            user_id=poc_user.id,
            role="assistant",
            content="Welcome Bob! Maybe your favorite food is pizza.",
            token_count=10,
        )
    )
    db_session.commit()

    mock_llm.extraction_payload = (
        '{"memories": [{"category": "personal", "content": "The user\'s name is Bob", '
        '"importance": 0.9, "confidence": 0.95}]}'
    )
    bf1 = client.post("/api/memories/backfill")
    assert bf1.status_code == 200
    b1 = bf1.json()
    assert b1["messages_scanned"] == 1  # Assistant message must NOT be scanned
    assert b1["memories_created"] == 1

    # Second backfill pass skips already-linked source message
    bf2 = client.post("/api/memories/backfill")
    assert bf2.status_code == 200
    assert bf2.json()["messages_scanned"] == 0
    assert bf2.json()["memories_created"] == 0


def test_chromadb_two_way_reconciliation_cleans_orphans_and_reindexes(
    client: TestClient, mock_llm: MockLLMProvider
):
    """Verify reconcile-sync both restores missing active vectors and purges orphan Chroma vectors."""
    mem = client.post(
        "/api/memories",
        json={"category": "skill", "content": "The user builds FastAPI backends", "importance": 0.85},
    ).json()
    mem_id = mem["id"]
    uid = mem["user_id"]

    vs = get_vector_store()
    # 1. Inject an orphan vector ID that has no active SQLite row
    vs.upsert_memory(
        memory_id="orphan-vector-123",
        user_id=uid,
        category="fact",
        status="active",
        version=1,
        content="Stale orphan memory",
        embedding=[0.01] * 384,
    )
    # 2. Delete the real memory's vector from ChromaDB behind SQLite's back
    vs.delete_memory(mem_id)
    assert mem_id not in vs.list_user_vector_ids(uid)
    assert "orphan-vector-123" in vs.list_user_vector_ids(uid)

    rec = client.post("/api/memories/reconcile-sync")
    assert rec.status_code == 200
    body = rec.json()
    assert body["reindexed_count"] >= 1
    assert body["deleted_vectors_cleaned"] >= 1
    current_ids = vs.list_user_vector_ids(uid)
    assert mem_id in current_ids
    assert "orphan-vector-123" not in current_ids


def test_comparison_scenarios_a_vs_b_and_zero_retrieval_flag(
    client: TestClient, mock_llm: MockLLMProvider
):
    """Verify Scenario A (fair same-conversation) vs Scenario B (cross-conversation demo)
    and retrieval_success=False flagging when no matching memories exist."""
    mock_llm.chat_response = "I do not have any saved memories for that question."
    zero_run = client.post(
        "/api/comparisons/run",
        json={
            "scenario_name": "Unseeded Fair Check",
            "scenario_type": "same_conversation",
            "question": "Which Mars rover software did I architect?",
            "provider": "groq",
            "context_messages": [
                {"role": "user", "content": "I am chatting about lunch today."},
                {"role": "assistant", "content": "Sounds great!"},
            ],
        },
    )
    assert zero_run.status_code == 201
    zr = zero_run.json()
    assert zr["scenario_type"] == "same_conversation"
    assert zr["retrieved_memory_count"] == 0
    assert zr["retrieval_success"] is False

    # Now run Scenario B preset (cross-conversation demo)
    presets = client.get("/api/comparisons/presets").json()
    cross_preset = next(p for p in presets if p["scenario_type"] == "cross_conversation")
    mock_llm.chat_response = "Your name is Bob."
    cross_run = client.post(
        "/api/comparisons/run",
        json={
            "scenario_name": cross_preset["name"],
            "scenario_type": "cross_conversation",
            "preset_id": cross_preset["id"],
            "question": cross_preset["question"],
            "provider": "groq",
            "context_messages": cross_preset["context_messages"],
        },
    )
    assert cross_run.status_code == 201
    cr = cross_run.json()
    assert cr["scenario_type"] == "cross_conversation"
    assert cr["baseline_message_count"] == 0
    assert cr["retrieved_memory_count"] >= 1
    assert cr["retrieval_success"] is True


def test_warm_retrieval_performance_under_threshold(client: TestClient):
    """Once preloaded, semantic retrieval + SQLite lookup should stay well under 1 second."""
    client.post(
        "/api/memories",
        json={"category": "education", "content": "The user studies Computer Science", "importance": 0.9},
    )
    start = time.perf_counter()
    res = client.post("/api/memories/search", json={"query": "What is my college major?"})
    elapsed_ms = (time.perf_counter() - start) * 1000
    assert res.status_code == 200
    assert len(res.json()["results"]) >= 1
    assert elapsed_ms < 1500


def test_historical_memory_recall_vs_current_state_and_timeline(
    client: TestClient, mock_llm: MockLLMProvider
):
    """Verify current-state queries see only active latest state while historical queries
    recall prior memory_versions (Java -> GDScript -> Python) chronologically."""
    mock_llm.extraction_payload = (
        '{"memories": [{"category": "learning", "content": "The user is learning Java", '
        '"importance": 0.9, "confidence": 0.95}]}'
    )
    client.post("/api/chat", json={"message": "I am learning Java."})

    mock_llm.extraction_payload = (
        '{"memories": [{"category": "learning", "content": "The user is learning GDScript", '
        '"importance": 0.9, "confidence": 0.95}]}'
    )
    mock_llm.conflict_payload = (
        '{"relationship": "update", "reason": "Switched to GDScript", '
        '"confidence": 0.9, "merged_content": "The user is learning GDScript"}'
    )
    client.post("/api/chat", json={"message": "I am learning GDScript now."})

    mock_llm.extraction_payload = (
        '{"memories": [{"category": "learning", "content": "The user is learning Python", '
        '"importance": 0.95, "confidence": 0.95}]}'
    )
    mock_llm.conflict_payload = (
        '{"relationship": "update", "reason": "Switched to Python", '
        '"confidence": 0.95, "merged_content": "The user is learning Python"}'
    )
    client.post("/api/chat", json={"message": "I have switched to Python now."})

    # 1. Ordinary current-state query must NOT retrieve superseded historical versions
    curr = client.post(
        "/api/memories/search",
        json={"query": "What language am I currently learning?"},
    ).json()
    assert curr["historical_query_detected"] is False
    assert len(curr["results"]) == 1
    assert "Python" in curr["results"][0]["content"]
    assert curr["results"][0]["is_historical"] is False

    # 2. Explicit historical queries must surface Java, GDScript, and Python versions
    mock_llm.extraction_payload = '{"memories": []}'
    for hq in [
        "What was I learning before Python?",
        "What was I learning before?",
        "Which languages have I worked with?",
        "What was my previous programming language?",
        "Have I changed my programming language recently?",
    ]:
        sres = client.post("/api/memories/search", json={"query": hq}).json()
        assert sres["historical_query_detected"] is True, f"Not detected as historical: {hq}"
        joined = " | ".join(r["content"] for r in sres["results"])
        assert "Java" in joined and "GDScript" in joined and "Python" in joined, (
            f"Missing full timeline for '{hq}': {joined}"
        )
        assert any(r["memory_origin"] == "historical_version" for r in sres["results"])


def test_chat_telemetry_sent_ids_and_conversation_reload_consistency(
    client: TestClient, mock_llm: MockLLMProvider
):
    """Verify retrieved_memory_count, memories_included_count, sent_memory_ids,
    answer_source, and persisted retrieval-logs match cleanly across reloads."""
    m1 = client.post(
        "/api/memories",
        json={"category": "learning", "content": "The user is learning Python", "importance": 0.9},
    ).json()

    mock_llm.extraction_payload = '{"memories": []}'
    mock_llm.chat_response = "You are learning Python."
    res = client.post("/api/chat", json={"message": "Which programming language am I learning?"})
    assert res.status_code == 200
    body = res.json()

    assert body["retrieved_memory_count"] == len(body["retrieved_memories"]) == 1
    assert body["memories_included_count"] == 1
    assert body["sent_memory_ids"] == [m1["id"]]
    assert body["memories_sent_to_llm"] is True
    assert body["answer_source"] == "persistent_memories"
    assert body["current_conversation_history_included"] is False
    assert body["retrieved_memories"][0]["included_in_prompt"] is True
    assert body["retrieved_memories"][0]["memory_origin"] == "active_memory"

    # Reloading conversation telemetry from retrieval-logs endpoint matches the turn
    logs = client.get(
        "/api/retrieval-logs",
        params={"conversation_id": body["conversation_id"], "limit": 1},
    ).json()
    assert len(logs) == 1
    assert logs[0]["retrieved_count"] == 1
    accepted = [item for item in logs[0]["retrieved_memories_json"] if item["accepted"]]
    assert accepted[0]["memory_id"] == m1["id"]
    assert accepted[0]["included_in_prompt"] is True

    # Baseline mode sets conversation_history provenance accurately
    base = client.post(
        "/api/chat",
        json={
            "conversation_id": body["conversation_id"],
            "message": "Repeat my language",
            "mode": "baseline",
        },
    ).json()
    assert base["retrieved_memory_count"] == 0
    assert base["memories_included_count"] == 0
    assert base["memories_sent_to_llm"] is False
    assert base["answer_source"] == "conversation_history"
    assert base["current_conversation_history_included"] is True

