import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from kai.ai.ollama import OllamaMessage
from kai.config import Settings
from kai.interfaces.server import create_app
from kai.tools.approvals import ApprovalManager
from kai.tools.registry import ApprovalRequest, ToolRisk


class FakeStreamingClient:
    def __init__(self, responses):
        self.responses = iter(responses)

    async def chat(self, messages, tools):
        return next(self.responses)

    async def chat_stream(self, messages, tools, on_token=None):
        msg = next(self.responses)
        if msg.content and on_token is not None:
            for part in msg.content.split(" "):
                delta = part + " "
                maybe = on_token(delta)
                if maybe is not None:
                    await maybe
        return msg


@pytest.mark.asyncio
async def test_approval_manager_resolve_and_timeout() -> None:
    manager = ApprovalManager(timeout_seconds=0.05)
    request = ApprovalRequest(
        tool_name="open_website",
        risk=ToolRisk.MODERATE,
        arguments_json='{"url":"https://example.com/"}',
    )

    # Timed out -> fail closed (False)
    assert await manager.request_approval(request) is False

    # Approved via resolve()
    seen_ids: list[str] = []

    async def notify(event):
        seen_ids.append(event["approval_id"])

    task = asyncio.create_task(manager.request_approval(request, notify=notify))
    await asyncio.sleep(0.01)
    assert len(seen_ids) == 1
    assert manager.resolve(seen_ids[0], True) is True
    assert await task is True
    assert manager.resolve("missing", True) is False


def test_server_rest_endpoints_and_ui(repository, tmp_path) -> None:
    app = create_app(
        settings=Settings(database_path=tmp_path / "kai.db"),
        repository=repository,
        client=FakeStreamingClient([]),
    )
    client = TestClient(app)

    assert client.get("/").status_code == 200
    health = client.get("/api/health").json()
    assert health["status"] == "ok"

    created = client.post("/api/conversations").json()
    conv_id = created["id"]
    assert (
        client.patch(
            f"/api/conversations/{conv_id}", json={"title": "My Chat"}
        ).status_code
        == 200
    )
    convs = client.get("/api/conversations").json()
    assert any(c["id"] == conv_id and c["title"] == "My Chat" for c in convs)

    assert (
        client.post(f"/api/conversations/{conv_id}/archive").status_code == 200
    )
    assert (
        client.get("/api/conversations").json() == []
    )

    mem = repository.create_memory("Prefers dark mode", "user_preference")
    assert len(client.get("/api/memories").json()) == 1
    assert client.delete(f"/api/memories/{mem['id']}").status_code == 200
    assert client.get("/api/memories").json() == []


def test_websocket_chat_streaming_and_approval(repository, tmp_path) -> None:
    fake_client = FakeStreamingClient(
        [
            OllamaMessage.model_validate(
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call-1",
                            "function": {
                                "name": "save_memory",
                                "arguments": {
                                    "content": "User likes dark UI.",
                                    "category": "user_preference",
                                },
                            },
                        }
                    ],
                }
            ),
            OllamaMessage(role="assistant", content="Saved your preference."),
        ]
    )
    app = create_app(
        settings=Settings(database_path=tmp_path / "kai.db"),
        repository=repository,
        client=fake_client,
    )
    client = TestClient(app)
    conv_id = client.post("/api/conversations").json()["id"]

    events: list[dict] = []
    with client.websocket_connect("/ws/chat") as ws:
        ws.send_json(
            {
                "type": "chat",
                "conversation_id": conv_id,
                "message": "Remember that I like dark UI.",
            }
        )
        while True:
            event = ws.receive_json()
            events.append(event)
            if event["type"] == "approval_request":
                assert event["tool_name"] == "save_memory"
                assert event["risk"] == "high"
                ws.send_json(
                    {
                        "type": "approval_response",
                        "approval_id": event["approval_id"],
                        "approved": True,
                    }
                )
            elif event["type"] in {"done", "error"}:
                break

    assert any(e["type"] == "tool_result" and e["status"] == "succeeded" for e in events)
    assert any(e["type"] == "done" and "Saved your preference." in e["content"] for e in events)
    assert len(repository.list_memories()) == 1
