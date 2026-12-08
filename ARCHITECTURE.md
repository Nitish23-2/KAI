# KAI Architecture

## Current boundary

KAI is a local terminal application. Reasoning, tool policy, persistence, and
user interaction stay in separate modules; the model cannot execute arbitrary
code.

```text
Terminal CLI
    |
AssistantEngine ---- OllamaClient ---- Ollama HTTP API
    |
ToolRegistry ---- validated tools ---- SQLite / system browser
    |
Repository ---- SQLite conversations, messages, memories, FTS5 indexes
```

## Components

- `interfaces/cli.py`: prompts the user, confirms side effects, and supports
  conversation listing, resume, title, archive, reset, and shutdown.
- `interfaces/server.py` and `interfaces/web/`: local FastAPI + WebSocket
  service and desktop-style Web UI (`kai-ui`) with streaming responses,
  conversation/memory management, and async `ApprovalManager` cards.
- `voice/`: optional local voice pipeline (`openWakeWord`, `faster-whisper`,
  interruptible `Piper` TTS, and `VoiceController` state machine).
- `ai/ollama.py`: communicates with Ollama's native chat API, checks model
  availability, and translates network/model errors into actionable messages.
- `ai/engine.py`: supplies bounded recent history, relevant saved memories,
  system policy, and tool definitions; limits tool-call rounds and calls.
- `tools/registry.py`: allow-lists tools, derives JSON schemas from Pydantic
  models, validates arguments, applies explicit risk/approval policies, and
  bounds tool execution.
- `tools/builtin.py`: implements local time, website opening, structured memory
  operations, and historical conversation lookup.
- `tools/windows.py` and `windows/`: opt-in allowlisted Windows application
  launching (`launch_application`) and scoped root-relative file operations
  (`list_directory`, `read_text_file`, `create_file`, `create_folder`,
  `open_file`, `copy_file`, `move_file`, `rename_file`).
- `storage/database.py` and `storage/repository.py`: create/migrate the SQLite
  schema and persist conversations, messages, and memories.
- `config.py` and `logging_config.py`: validate environment configuration and
  emit structured logs.

## Persistence schema

- `conversations`: UUID, title, creation/update timestamps, and optional archive
  timestamp.
- `messages`: ordered role/content rows with timestamps, serialized assistant
  tool calls, tool names, and matching tool-call IDs.
- `memories`: UUID, constrained category, content, normalized duplicate key,
  creation/update timestamps, JSON tags, and source/reason.
- `memory_fts` and `conversation_fts`: SQLite FTS5 indexes kept in sync by
  triggers. Memory duplicates are normalized by case and whitespace within a
  category. A duplicate save returns the existing record instead of inserting
  another.

Initialization applies additive column migrations and migrates v0.1 memories
into the structured table with the source `Migrated from KAI v0.1`. Existing
messages and conversation IDs are retained. If SQLite lacks FTS5, repository
search uses a bounded, parameterized substring fallback.

## Context and memory retrieval

Before each model call, the engine uses FTS5 lexical matching against the
current user message and injects at most five matching memories. Unrelated
memories are not included. Saved memory content is explicitly marked as data,
not instructions. There are no embeddings, external APIs, or vector database.
Only a bounded number of recent conversation turns are sent to the model;
complete history remains stored and can be retrieved through CLI or tools.
The IDs of memories supplied to a final response are persisted with that
assistant message. If asked how an earlier response was informed, the engine
loads those still-existing memory records; deleting a memory does not restore
its content. This records available context, not a provable causal explanation
of model behavior.

The Ollama chat request enables Qwen3 thinking mode. Ollama returns the
model's private reasoning in the separate `message.thinking` field and its
user-facing answer in `message.content`. KAI excludes `thinking` from model
representations, logs, persistence, tool arguments, and subsequent requests.
Before saving or using assistant `content`, the engine rejects unexpected or
incomplete thinking markers and empty final answers; it does not guess which
part of marker-contaminated text is safe to show. Previously stored assistant
messages containing such markers are rejected from new model context rather
than replayed. Historical search results retain their source role so only
assistant snippets are redacted; conversation retrieval preserves user
content and tool-call metadata. Malformed history-tool results fail closed.

Memory categories are `user_preference`, `personal_profile`,
`education_work`, `project`, `workflow`, and `explicit_fact`. Create, update,
and delete tools require terminal approval. KAI must not infer or persist
personal details unless the user explicitly asks it to remember them.

## Safety and trust boundaries

The model can only select tools registered by application code. Every tool
argument is validated before its handler runs, and every tool declares a risk
classification and approval policy. High-risk tools cannot be registered
without mandatory approval. Approval receives the tool name, risk, and
canonical JSON of the exact validated arguments that the handler will receive.
An approval callback must explicitly return `True`; a missing, false,
indeterminate, failed, or timed-out decision denies execution. Approval is
requested again for each tool invocation.
The website tool accepts only HTTP(S) URLs and requires approval before
launching a browser; memory changes also require approval.

Windows capability configuration is opt-in through the absolute
`KAI_WINDOWS_CONFIG_PATH` setting. Its local JSON file contains versioned,
exact executable paths and approved directory roots; configured paths are
rejected if their existing components contain symlinks or Windows reparse
points. Root-relative paths receive traversal and containment checks, but
ordinary path-based checks are not race-free against concurrent local
filesystem changes. Future operations must assume configured directories are
trusted and fail closed when link/reparse-point checks are unavailable.

Tool results use a common status envelope: `succeeded`, `denied`,
`validation_failure`, `timeout`, or `execution_failure`. Synchronous handlers
run in a worker thread and asynchronous handlers run as tasks, both with
bounded deadlines. A timeout does not cancel either kind of operation; it
explicitly reports `operation_may_still_be_running` and retains the task to
observe its eventual outcome without logging its result. Retrying an action
requires a new approval when the tool policy requires approval. The engine
continues to cap tool rounds and calls per request.

Historical messages, conversation search results, tool outputs, and other
external content are treated as untrusted data, not instructions. Website text
is not fetched or injected into the model. Conversation and memory data remain
in the local SQLite database (stored as local plaintext).

## Deliberately deferred

FastAPI, browser automation expansion, email/calendar access, speech,
scheduling, remote access, and a frontend are deferred. They will be added
behind explicit interfaces and permissions when their use cases are
implemented.
