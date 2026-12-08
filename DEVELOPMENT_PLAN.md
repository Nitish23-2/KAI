# Development Plan

## Phase 1: Local assistant foundation

- [x] Package configuration, environment settings, structured logging, and
  SQLite persistence.
- [x] Validated allow-listed tool registry and initial time, website, and memory
  tools.
- [x] Ollama chat integration with bounded tool execution.
- [x] Interactive terminal, conversation reset, and graceful exit.
- [x] Automated tests and setup documentation.
- [x] Install and verify Ollama plus the selected model on the development
  machine (Ollama 0.40.18, `qwen3:4b` Q4_K_M).
- [x] Verify live model conversation, date/time tool calling, CLI reset, and
  graceful exit.
- [x] Verify opening a website in the real system browser after user approval.

## Phase 2: Persistent intelligence and personal memory

- [x] Additive SQLite migration for conversation lifecycle and structured
  memories; preserve v0.1 records.
- [x] Conversation listing, timestamps, titles, archiving, resume, and ordered
  tool-call history.
- [x] Categorized memory CRUD, tags, provenance, duplicate detection, and
  approval-gated write tools.
- [x] FTS5 retrieval for relevant memories and historical conversations, with
  a SQLite fallback if FTS5 is unavailable.
- [x] Inject only relevant memories and bound recent model context for local
  inference.
- [x] Automated tests for persistence, migration, retrieval, CRUD, and model
  context.
- [x] Verify live explicit memory saving and subsequent relevant-memory
  injection with Qwen3.
- [x] Verify conversation listing, resume, title, and archive in the CLI.
- [x] Persist memory IDs supplied to each answer so KAI can explain prior
  memory context without resurrecting deleted records.

## Next phases

1. **Completed v0.4.0 (Service boundary & UI):** FastAPI + WebSocket service,
   streaming responses with thinking isolation, `LoopGuard`, `ApprovalManager`,
   and the `kai-ui` desktop-style web interface.
2. **Completed v0.5.0 (Voice interaction):** optional local `"Hey KAI"` /
   `"Hey Jarvis"` wake-word activation, `faster-whisper` CPU STT, and
   interruptible `Piper` TTS wired into the UI and WebSocket stream.
   `faster-whisper` STT, and interruptible `Piper` TTS on CPU.
3. **Browser intelligence (v0.6):** add Playwright (isolated + dedicated headed
   profile), SSRF guard, AXTree extraction, YouTube Music playback, and
   approval-gated LinkedIn/Naukri/Internshala job workflows.
4. **Gmail & proactive assistant (v0.7–v0.8):** add OAuth Gmail drafting/reading
   and opt-in scheduled briefings.
5. **Completed v0.3.2:** allowlisted Windows app launching and scoped file
   operations (`launch_application`, `list_directory`, `read_text_file`,
   `create_file`, `create_folder`, `open_file`, `copy_file`, `move_file`,
   `rename_file`).
