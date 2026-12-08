import json

import httpx
import pytest

from kai.ai.ollama import OllamaClient, OllamaError


@pytest.mark.asyncio
async def test_chat_parses_assistant_tool_call() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["model"] == "qwen3:4b"
        assert payload["options"]["num_ctx"] == 4096
        assert payload["options"]["num_predict"] == 512
        assert payload["stream"] is False
        assert payload["think"] is True
        return httpx.Response(
            200,
            json={
                "message": {
                    "role": "assistant",
                    "content": "",
                    "thinking": "private model reasoning",
                    "tool_calls": [
                        {
                            "function": {
                                "name": "get_current_datetime",
                                "arguments": {},
                            }
                        }
                    ],
                }
            },
        )

    client = OllamaClient(
        "http://ollama.test",
        "qwen3:4b",
        transport=httpx.MockTransport(handler),
    )

    message = await client.chat([], [])

    assert message.tool_calls[0].function.name == "get_current_datetime"
    assert message.thinking == "private model reasoning"
    assert "thinking" not in message.model_dump()
    assert "private model reasoning" not in repr(message)


@pytest.mark.asyncio
async def test_connection_error_has_actionable_message() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    client = OllamaClient(
        "http://ollama.test", "qwen3:4b", transport=httpx.MockTransport(handler)
    )

    with pytest.raises(OllamaError, match="Could not connect to Ollama"):
        await client.list_models()


@pytest.mark.asyncio
async def test_chat_stream_isolates_thinking_and_emits_content_deltas() -> None:
    lines = [
        json.dumps(
            {
                "message": {
                    "role": "assistant",
                    "content": "",
                    "thinking": "secret reasoning ",
                }
            }
        ),
        json.dumps({"message": {"role": "assistant", "content": "Hello "}}),
        json.dumps({"message": {"role": "assistant", "content": "world!"}}),
    ]
    body = ("\n".join(lines) + "\n").encode("utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["stream"] is True
        assert payload["think"] is True
        return httpx.Response(200, content=body)

    client = OllamaClient(
        "http://ollama.test",
        "qwen3:4b",
        transport=httpx.MockTransport(handler),
    )
    deltas: list[str] = []
    message = await client.chat_stream([], [], on_token=deltas.append)

    assert deltas == ["Hello ", "world!"]
    assert message.content == "Hello world!"
    assert "secret reasoning" not in message.content
