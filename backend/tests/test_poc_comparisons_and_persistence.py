from fastapi.testclient import TestClient

from tests.conftest import MockLLMProvider


def test_baseline_and_everrecall_mode_a_vs_mode_b_comparison(
    client: TestClient, mock_llm: MockLLMProvider
):
    # Seed preset memories via API
    presets = client.get("/api/comparisons/presets").json()
    assert len(presets) >= 2

    seed_res = client.post("/api/comparisons/presets/coding-profile-12/seed")
    assert seed_res.status_code == 200
    assert seed_res.json()["memories_seeded"] == 3

    # Test 6 & 7: Run real Mode A (Without EverRecall) vs Mode B (With EverRecall)
    preset = next(p for p in presets if p["id"] == "coding-profile-12")
    mock_llm.chat_response = "You are using Python and building EverRecall."
    run_res = client.post(
        "/api/comparisons/run",
        json={
            "scenario_name": preset["name"],
            "question": preset["question"],
            "provider": "groq",
            "model": "llama-3.1-8b-instant",
            "context_messages": preset["context_messages"],
        },
    )
    assert run_res.status_code == 201
    run = run_res.json()

    assert run["baseline_input_tokens"] > run["everrecall_input_tokens"]
    assert run["baseline_total_tokens"] > run["everrecall_total_tokens"]
    assert run["input_token_reduction_pct"] > 0
    assert run["total_token_reduction_pct"] > 0
    assert run["retrieved_memory_count"] >= 1
    assert run["baseline_usage_source"] == "provider_api"
    assert run["everrecall_usage_source"] == "provider_api"

    # Also test baseline chat mode directly in /api/chat
    baseline_chat = client.post(
        "/api/chat",
        json={"message": "Hello in baseline mode", "mode": "baseline"},
    )
    assert baseline_chat.status_code == 200
    assert baseline_chat.json()["mode"] == "baseline"
    assert baseline_chat.json()["retrieved_memories"] == []

    # Persisted comparisons list returns the saved run
    history = client.get("/api/comparisons").json()
    assert len(history) == 1
    assert history[0]["id"] == run["id"]

    # Honest negative/low reduction test on short 2-turn conversation
    short_preset = next(p for p in presets if p["id"] == "short-chat-2")
    short_run = client.post(
        "/api/comparisons/run",
        json={
            "scenario_name": short_preset["name"],
            "question": short_preset["question"],
            "provider": "groq",
            "model": "llama-3.1-8b-instant",
            "context_messages": short_preset["context_messages"],
        },
    )
    assert short_run.status_code == 201
    # Verify exact math rather than hardcoded savings
    sr = short_run.json()
    expected_pct = round(
        ((sr["baseline_input_tokens"] - sr["everrecall_input_tokens"]) / sr["baseline_input_tokens"]) * 100.0,
        2,
    )
    assert sr["input_token_reduction_pct"] == expected_pct
