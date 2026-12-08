# Changelog

## 0.5.0 - Local voice interaction ("Hey KAI")

- Added optional `[voice]` extra (`faster-whisper`, `openwakeword`,
  `piper-tts`, `sounddevice`, `numpy`) while keeping core CLI/UI functional
  without voice packages.
- Added `kai.voice` (`VoiceController`, `FasterWhisperSTT`, `PiperTTS`,
  `OpenWakeWordDetector`, `SentenceBuffer`) with wake-word listening,
  sentence-level streaming TTS, and immediate barge-in/stop interruption.
- Added `/api/voice/status`, `/api/voice/toggle`, `/api/voice/listen`, and
  `/api/voice/stop` endpoints plus `voice_state` / `voice_transcript` WebSocket
  events and UI controls.

## 0.4.0 - Service core, streaming, and desktop/web UI

- Added FastAPI + WebSocket service boundary (`kai.interfaces.server`) with
  REST endpoints for conversations, memories, health, and async approvals.
- Added `ApprovalManager` (`kai.tools.approvals`) for non-terminal UI/voice
  approval cards with bounded timeouts and fail-closed semantics.
- Added streaming Ollama chat (`OllamaClient.chat_stream`) and engine streaming
  (`AssistantEngine.respond_stream`) with thinking-marker isolation.
- Added `LoopGuard` (`kai.ai.loop_guard`) to block repeated identical or
  ping-pong tool-call loops.
- Added a dark-mode Web/Desktop UI (`kai-ui`) with streaming chat, conversation
  management, memory inspector, and interactive approval cards.

## 0.3.2 - Safe Windows application and file operations

- Added allowlisted Windows application launching (`launch_application`) using
  `shell=False` and validated exact `.exe` paths.
- Added scoped, root-relative filesystem tools (`list_directory`,
  `read_text_file`, `create_file`, `create_folder`, `open_file`, `copy_file`,
  `move_file`, `rename_file`) with no-overwrite semantics and symlink/reparse
  checks.
- Wired opt-in `KAI_WINDOWS_CONFIG_PATH` loading into the CLI (failing closed
  on invalid config) and intent-based tool exposure in the engine.
- Added unit tests for Windows application launching, scoped file operations,
  CLI config validation, and engine tool selection.

## 0.3.1 - Tool execution and permission contracts

- Added required risk and approval metadata for every registered tool.
- Bound approval to canonical validated arguments and showed risk and exact
  arguments in the CLI prompt.
- Standardized tool outcomes for success, denial, validation failure, timeout,
  and execution failure.
- Added bounded handler execution deadlines; timeouts explicitly report that a
  synchronous or asynchronous operation may still be running.
- Await async approval callbacks, fail closed for absent/indeterminate
  decisions, and require a fresh approval for each invocation.
- Kept existing tool round/call limits and added regression tests for approval,
  timeout, failure, and legacy tool behavior.

## 0.2.0 - Persistent intelligence and personal memory

- Added backward-compatible SQLite migration, titled/archivable conversations,
  searchable history, resume support, and persisted tool-call IDs.
- Added categorized memories with UUIDs, timestamps, tags, provenance,
  duplicate detection, update/delete, and explicit confirmation.
- Added SQLite FTS5 retrieval for relevant memories and prior discussions, with
  a fallback for SQLite builds without FTS5.
- Added relevant-memory context and bounded recent history to model requests.
- Treat retrieved historical messages and tool results as untrusted data.
- Added CLI conversation listing, resume, title, and archive commands.
- Added migration, CRUD, relevance, continuity, and failure-path tests.
- Verified live Qwen3 memory saving/retrieval and CLI conversation management.

## 0.1.0 - Initial foundation

- Added a modular terminal assistant using Ollama's local chat API.
- Added bounded, schema-validated tool calls with confirmation for browser
  launches and memory writes.
- Added SQLite conversation and memory persistence.
- Added setup, architecture, development roadmap, and automated tests.
- Verified live Qwen3 conversation, date/time tool calling, CLI controls, and
  approval-gated browser opening with Ollama on Windows.
