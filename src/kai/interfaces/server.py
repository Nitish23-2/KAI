import argparse
import asyncio
import logging
import os
import shutil
import sqlite3
import subprocess
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from kai.ai.engine import AssistantEngine
from kai.ai.ollama import OllamaClient, OllamaError
from kai.config import Settings
from kai.logging_config import configure_logging
from kai.storage.database import Database
from kai.storage.repository import Repository
from kai.tools.approvals import ApprovalManager
from kai.tools.builtin import register_builtin_tools
from kai.tools.registry import ApprovalRequest, ToolRegistry
from kai.tools.windows import register_windows_tools
from kai.voice.controller import VoiceController
from kai.voice.tts import SentenceBuffer
from kai.voice.types import VoiceState
from kai.windows.config import WindowsConfigError, load_windows_config

logger = logging.getLogger(__name__)
WEB_DIR = Path(__file__).parent / "web"


class TitleUpdate(BaseModel):
    title: str


class ApprovalDecision(BaseModel):
    approved: bool


class VoiceToggle(BaseModel):
    enabled: bool


def create_app(
    *,
    settings: Settings | None = None,
    repository: Repository | None = None,
    registry: ToolRegistry | None = None,
    client: OllamaClient | None = None,
    approval_manager: ApprovalManager | None = None,
    voice_controller: VoiceController | None = None,
) -> FastAPI:
    resolved_settings = settings or Settings.from_env()
    resolved_repo = repository or Repository(
        Database(resolved_settings.database_path)
    )
    resolved_registry = registry or ToolRegistry()
    windows_tools_enabled = False
    if registry is None:
        register_builtin_tools(resolved_registry, resolved_repo)
        if resolved_settings.windows_config_path is not None:
            windows_config = load_windows_config(
                resolved_settings.windows_config_path
            )
            register_windows_tools(resolved_registry, windows_config)
            windows_tools_enabled = True

    resolved_client = client or OllamaClient(
        resolved_settings.ollama_url,
        resolved_settings.model,
        resolved_settings.request_timeout_seconds,
        resolved_settings.context_size,
    )
    engine = AssistantEngine(
        resolved_client,
        resolved_registry,
        resolved_repo,
        resolved_settings.max_tool_rounds,
    )
    approvals = approval_manager or ApprovalManager()
    ws_clients: set[WebSocket] = set()

    async def broadcast(payload: dict[str, Any]) -> None:
        for ws in list(ws_clients):
            try:
                await ws.send_json(payload)
            except Exception:
                ws_clients.discard(ws)

    async def on_voice_state(new_state: VoiceState) -> None:
        await broadcast({"type": "voice_state", "state": new_state.value})

    async def on_voice_transcript(transcript: str) -> None:
        await broadcast({"type": "voice_transcript", "text": transcript})

    voice = voice_controller or VoiceController(
        on_state=on_voice_state,
        on_transcript=on_voice_transcript,
    )

    app = FastAPI(title="KAI Assistant", version="0.5.0")
    app.state.repository = resolved_repo
    app.state.engine = engine
    app.state.approvals = approvals
    app.state.settings = resolved_settings
    app.state.voice = voice

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "model": resolved_settings.model,
            "fts5_available": resolved_repo.database.fts5_available,
            "windows_tools_enabled": windows_tools_enabled,
        }

    @app.get("/api/conversations")
    async def list_conversations(
        include_archived: bool = False, limit: int = 30
    ) -> list[dict[str, Any]]:
        return resolved_repo.list_conversations(
            limit=max(1, min(limit, 100)),
            include_archived=include_archived,
        )

    @app.post("/api/conversations")
    async def create_conversation() -> dict[str, str]:
        conversation_id = resolved_repo.create_conversation()
        return {"id": conversation_id}

    @app.get("/api/conversations/{conversation_id}")
    async def get_conversation(conversation_id: str) -> dict[str, Any]:
        conversation = resolved_repo.get_conversation(conversation_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        messages = [
            msg
            for msg in resolved_repo.get_messages(conversation_id)
            if msg["role"] in {"user", "assistant"} and msg.get("content", "").strip()
        ]
        return {**conversation, "messages": messages}

    @app.patch("/api/conversations/{conversation_id}")
    async def rename_conversation(
        conversation_id: str, body: TitleUpdate
    ) -> dict[str, str]:
        try:
            resolved_repo.set_conversation_title(conversation_id, body.title)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"status": "updated"}

    @app.post("/api/conversations/{conversation_id}/archive")
    async def archive_conversation(conversation_id: str) -> dict[str, str]:
        try:
            resolved_repo.archive_conversation(conversation_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"status": "archived"}

    @app.get("/api/memories")
    async def list_memories(limit: int = 50) -> list[dict[str, Any]]:
        return resolved_repo.list_memories(limit=max(1, min(limit, 100)))

    @app.delete("/api/memories/{memory_id}")
    async def delete_memory(memory_id: str) -> dict[str, Any]:
        deleted = resolved_repo.delete_memory(memory_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Memory not found.")
        return {"deleted": True, "memory_id": memory_id}

    @app.post("/api/approvals/{approval_id}")
    async def resolve_approval(
        approval_id: str, body: ApprovalDecision
    ) -> dict[str, Any]:
        resolved = approvals.resolve(approval_id, body.approved is True)
        if not resolved:
            raise HTTPException(
                status_code=404, detail="Approval request not found or expired."
            )
        return {"resolved": True, "approved": body.approved is True}

    @app.get("/api/voice/status")
    async def voice_status() -> dict[str, Any]:
        return voice.status()

    @app.post("/api/voice/toggle")
    async def voice_toggle(body: VoiceToggle) -> dict[str, Any]:
        if body.enabled:
            try:
                voice.start(asyncio.get_running_loop())
            except RuntimeError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        else:
            voice.disable()
        return voice.status()

    @app.post("/api/voice/listen")
    async def voice_listen() -> dict[str, Any]:
        try:
            voice.trigger_listen()
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return voice.status()

    @app.post("/api/voice/stop")
    async def voice_stop() -> dict[str, Any]:
        voice.interrupt()
        return voice.status()

    @app.websocket("/ws/chat")
    async def chat_websocket(websocket: WebSocket) -> None:
        await websocket.accept()
        ws_clients.add(websocket)
        send_lock = asyncio.Lock()
        active_task: asyncio.Task[None] | None = None

        async def send_event(payload: dict[str, Any]) -> None:
            async with send_lock:
                await websocket.send_json(payload)

        async def confirm(request: ApprovalRequest) -> bool:
            return await approvals.request_approval(request, notify=send_event)

        async def run_turn(conversation_id: str, message: str) -> None:
            sentence_buffer = SentenceBuffer()

            async def handle_event(event: dict[str, Any]) -> None:
                await send_event(event)
                if voice.enabled and event.get("type") == "token":
                    for sentence in sentence_buffer.push(event.get("delta", "")):
                        await asyncio.to_thread(voice.speak_text, sentence)

            try:
                response_text = await engine.respond_stream(
                    conversation_id,
                    message,
                    confirm,
                    on_event=handle_event,
                )
                if voice.enabled:
                    tail = sentence_buffer.flush()
                    if tail:
                        await asyncio.to_thread(voice.speak_text, tail)
                await send_event(
                    {
                        "type": "done",
                        "conversation_id": conversation_id,
                        "content": response_text,
                    }
                )
            except (OllamaError, ValueError, KeyError, sqlite3.Error) as exc:
                logger.error("WebSocket chat failed: %s", exc)
                await send_event({"type": "error", "message": str(exc)})

        try:
            while True:
                data = await websocket.receive_json()
                msg_type = data.get("type")
                if msg_type == "approval_response":
                    approvals.resolve(
                        str(data.get("approval_id", "")),
                        data.get("approved") is True,
                    )
                    continue
                if msg_type != "chat":
                    await send_event(
                        {"type": "error", "message": "Unsupported message type."}
                    )
                    continue
                if active_task is not None and not active_task.done():
                    await send_event(
                        {
                            "type": "error",
                            "message": "Please wait for the current response to finish.",
                        }
                    )
                    continue
                conversation_id = str(data.get("conversation_id") or "").strip()
                if not conversation_id:
                    conversation_id = resolved_repo.create_conversation()
                    await send_event(
                        {
                            "type": "conversation_created",
                            "conversation_id": conversation_id,
                        }
                    )
                message = str(data.get("message") or "")
                active_task = asyncio.create_task(
                    run_turn(conversation_id, message)
                )
        except WebSocketDisconnect:
            ws_clients.discard(websocket)
            if active_task is not None and not active_task.done():
                active_task.cancel()

    if WEB_DIR.is_dir():
        app.mount(
            "/static", StaticFiles(directory=str(WEB_DIR)), name="static"
        )

        @app.get("/")
        async def index() -> FileResponse:
            return FileResponse(WEB_DIR / "index.html")

    return app


def _open_app_window(url: str) -> None:
    time.sleep(0.8)
    for browser in ("msedge", "chrome"):
        exe = shutil.which(browser)
        if exe:
            try:
                subprocess.Popen([exe, f"--app={url}"], shell=False)
                return
            except OSError:
                pass
    webbrowser.open(url, new=2)


def main() -> None:
    configure_logging()
    parser = argparse.ArgumentParser(description="Start KAI Desktop/Web UI")
    parser.add_argument(
        "--host", default=os.getenv("KAI_HOST", "127.0.0.1")
    )
    parser.add_argument(
        "--port", type=int, default=int(os.getenv("KAI_PORT", "8765"))
    )
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    try:
        app = create_app()
    except (ValueError, WindowsConfigError, sqlite3.Error, OSError) as exc:
        logger.exception("Cannot start KAI server")
        print(f"Cannot start KAI UI: {exc}")
        raise SystemExit(1) from exc

    url = f"http://{args.host}:{args.port}"
    print(f"KAI UI running at {url}")
    if not args.no_browser:
        threading.Thread(
            target=_open_app_window, args=(url,), daemon=True
        ).start()

    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
