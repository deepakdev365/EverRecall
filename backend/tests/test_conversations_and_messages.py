from fastapi.testclient import TestClient


def test_conversation_and_message_lifecycle(client: TestClient):
    created = client.post("/api/conversations", json={"title": "New Conversation"})
    assert created.status_code == 201
    conv_id = created.json()["id"]

    msg1 = client.post(
        f"/api/conversations/{conv_id}/messages",
        json={"role": "user", "content": "Hello, I am building an AI memory layer."},
    )
    assert msg1.status_code == 201
    assert msg1.json()["conversation_id"] == conv_id
    assert msg1.json()["token_count"] > 0

    msgs = client.get(f"/api/conversations/{conv_id}/messages")
    assert msgs.status_code == 200
    assert len(msgs.json()) == 1

    listed = client.get("/api/conversations")
    assert listed.status_code == 200
    assert listed.json()[0]["message_count"] == 1

    deleted = client.delete(f"/api/conversations/{conv_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/conversations/{conv_id}").status_code == 404
