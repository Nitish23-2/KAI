const state = {
  conversationId: null,
  ws: null,
  streamingBubble: null,
  streamingText: "",
  busy: false,
  toolChips: new Map(),
};

const els = {
  messages: document.getElementById("messages"),
  form: document.getElementById("chat-form"),
  input: document.getElementById("chat-input"),
  sendBtn: document.getElementById("send-btn"),
  newChatBtn: document.getElementById("new-chat-btn"),
  tabChats: document.getElementById("tab-chats"),
  tabMemories: document.getElementById("tab-memories"),
  chatsPanel: document.getElementById("chats-panel"),
  memoriesPanel: document.getElementById("memories-panel"),
  showArchived: document.getElementById("show-archived"),
  conversationList: document.getElementById("conversation-list"),
  memoryList: document.getElementById("memory-list"),
  activeTitle: document.getElementById("active-title"),
  modelBadge: document.getElementById("model-badge"),
  wsBadge: document.getElementById("ws-badge"),
  voiceToggleBtn: document.getElementById("voice-toggle-btn"),
  voiceTalkBtn: document.getElementById("voice-talk-btn"),
  voiceStopBtn: document.getElementById("voice-stop-btn"),
};

function scrollToBottom() {
  els.messages.scrollTop = els.messages.scrollHeight;
}

function appendMessage(role, text) {
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  div.textContent = text;
  els.messages.appendChild(div);
  scrollToBottom();
  return div;
}

function setBusy(busy) {
  state.busy = busy;
  els.sendBtn.disabled = busy;
}

async function apiJson(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || res.statusText);
  }
  return res.json();
}

async function loadHealth() {
  try {
    const data = await apiJson("/api/health");
    els.modelBadge.textContent = `model: ${data.model}`;
  } catch {
    els.modelBadge.textContent = "model: unavailable";
  }
}

async function loadConversations() {
  const includeArchived = els.showArchived.checked;
  const items = await apiJson(
    `/api/conversations?include_archived=${includeArchived}`
  );
  els.conversationList.innerHTML = "";
  for (const item of items) {
    const card = document.createElement("div");
    card.className = "list-item";
    if (item.id === state.conversationId) {
      card.classList.add("active");
    }

    const title = document.createElement("div");
    title.className = "list-item-title";
    title.textContent = item.title || "Untitled conversation";

    const meta = document.createElement("div");
    meta.className = "list-item-meta";
    const count = document.createElement("span");
    count.textContent = `${item.message_count} msgs${item.archived_at ? " · archived" : ""}`;
    meta.appendChild(count);

    if (!item.archived_at) {
      const archiveBtn = document.createElement("button");
      archiveBtn.className = "mini-btn";
      archiveBtn.type = "button";
      archiveBtn.textContent = "Archive";
      archiveBtn.addEventListener("click", async (e) => {
        e.stopPropagation();
        await apiJson(`/api/conversations/${item.id}/archive`, {
          method: "POST",
        });
        if (state.conversationId === item.id) {
          await startNewConversation();
        }
        await loadConversations();
      });
      meta.appendChild(archiveBtn);
    }

    card.appendChild(title);
    card.appendChild(meta);
    card.addEventListener("click", () => selectConversation(item.id));
    els.conversationList.appendChild(card);
  }
}

async function selectConversation(conversationId) {
  const conv = await apiJson(`/api/conversations/${conversationId}`);
  state.conversationId = conv.id;
  els.activeTitle.textContent = conv.title || "Untitled conversation";
  els.messages.innerHTML = "";
  for (const msg of conv.messages) {
    appendMessage(msg.role, msg.content);
  }
  await loadConversations();
}

async function startNewConversation() {
  const created = await apiJson("/api/conversations", { method: "POST" });
  state.conversationId = created.id;
  els.activeTitle.textContent = "New Conversation";
  els.messages.innerHTML = "";
  await loadConversations();
}

async function loadMemories() {
  const items = await apiJson("/api/memories");
  els.memoryList.innerHTML = "";
  if (items.length === 0) {
    const empty = document.createElement("div");
    empty.className = "list-item-meta";
    empty.textContent = "No saved memories yet.";
    els.memoryList.appendChild(empty);
    return;
  }
  for (const mem of items) {
    const card = document.createElement("div");
    card.className = "list-item";

    const title = document.createElement("div");
    title.textContent = mem.content;

    const meta = document.createElement("div");
    meta.className = "list-item-meta";
    const cat = document.createElement("span");
    cat.textContent = mem.category;
    const delBtn = document.createElement("button");
    delBtn.className = "mini-btn";
    delBtn.type = "button";
    delBtn.textContent = "Delete";
    delBtn.addEventListener("click", async () => {
      await apiJson(`/api/memories/${mem.id}`, { method: "DELETE" });
      await loadMemories();
    });
    meta.appendChild(cat);
    meta.appendChild(delBtn);

    card.appendChild(title);
    card.appendChild(meta);
    els.memoryList.appendChild(card);
  }
}

function renderApprovalCard(event) {
  const card = document.createElement("div");
  card.className = "approval-card";

  const header = document.createElement("div");
  header.className = "approval-header";
  const label = document.createElement("span");
  label.textContent = `Permission requested: ${event.tool_name}`;
  const risk = document.createElement("span");
  risk.className = `risk-badge ${event.risk === "high" ? "high" : ""}`;
  risk.textContent = event.risk;
  header.appendChild(label);
  header.appendChild(risk);

  const args = document.createElement("pre");
  args.className = "approval-args";
  args.textContent = JSON.stringify(event.arguments, null, 2);

  const actions = document.createElement("div");
  actions.className = "approval-actions";
  const approveBtn = document.createElement("button");
  approveBtn.className = "btn-approve";
  approveBtn.type = "button";
  approveBtn.textContent = "Approve";
  const denyBtn = document.createElement("button");
  denyBtn.className = "btn-deny";
  denyBtn.type = "button";
  denyBtn.textContent = "Deny";

  const decide = (approved) => {
    approveBtn.disabled = true;
    denyBtn.disabled = true;
    state.ws.send(
      JSON.stringify({
        type: "approval_response",
        approval_id: event.approval_id,
        approved,
      })
    );
    const status = document.createElement("div");
    status.className = "list-item-meta";
    status.textContent = approved ? "Approved by user." : "Denied by user.";
    actions.replaceWith(status);
  };

  approveBtn.addEventListener("click", () => decide(true));
  denyBtn.addEventListener("click", () => decide(false));
  actions.appendChild(approveBtn);
  actions.appendChild(denyBtn);

  card.appendChild(header);
  card.appendChild(args);
  card.appendChild(actions);
  els.messages.appendChild(card);
  scrollToBottom();
}

function connectWebSocket() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(`${proto}//${location.host}/ws/chat`);
  state.ws = ws;

  ws.addEventListener("open", () => {
    els.wsBadge.textContent = "connected";
    els.wsBadge.className = "pill status-online";
  });

  ws.addEventListener("close", () => {
    els.wsBadge.textContent = "reconnecting";
    els.wsBadge.className = "pill status-offline";
    setBusy(false);
    setTimeout(connectWebSocket, 1500);
  });

  ws.addEventListener("message", async (msgEvent) => {
    const data = JSON.parse(msgEvent.data);
    if (data.type === "conversation_created") {
      state.conversationId = data.conversation_id;
      return;
    }
    if (data.type === "token") {
      if (!state.streamingBubble) {
        state.streamingBubble = appendMessage("assistant", "");
        state.streamingText = "";
      }
      state.streamingText += data.delta;
      state.streamingBubble.textContent = state.streamingText;
      scrollToBottom();
      return;
    }
    if (data.type === "tool_start") {
      state.streamingBubble = null;
      state.streamingText = "";
      const chip = document.createElement("div");
      chip.className = "tool-chip";
      chip.textContent = `Running tool: ${data.tool}...`;
      els.messages.appendChild(chip);
      state.toolChips.set(data.call_id, chip);
      scrollToBottom();
      return;
    }
    if (data.type === "tool_result") {
      const chip = state.toolChips.get(data.call_id);
      if (chip) {
        chip.textContent = `Tool ${data.tool}: ${data.status} (${data.duration_ms}ms)`;
        state.toolChips.delete(data.call_id);
      }
      return;
    }
    if (data.type === "approval_request") {
      renderApprovalCard(data);
      return;
    }
    if (data.type === "done") {
      if (!state.streamingBubble && data.content) {
        appendMessage("assistant", data.content);
      }
      state.streamingBubble = null;
      state.streamingText = "";
      setBusy(false);
      await loadConversations();
      if (!els.memoriesPanel.classList.contains("hidden")) {
        await loadMemories();
      }
      return;
    }
    if (data.type === "error") {
      state.streamingBubble = null;
      state.streamingText = "";
      appendMessage("error", data.message || "Request failed.");
      setBusy(false);
      return;
    }
    if (data.type === "voice_state") {
      renderVoiceState({ enabled: data.state !== "disabled", state: data.state });
      return;
    }
    if (data.type === "voice_transcript" && data.text) {
      await sendMessageText(data.text);
    }
  });
}

function renderVoiceState(info) {
  const enabled = Boolean(info.enabled);
  const voiceState = info.state || "disabled";
  els.voiceToggleBtn.textContent = enabled ? `Voice: ${voiceState}` : "Voice: Off";
  els.voiceToggleBtn.classList.toggle("voice-active", enabled && voiceState === "idle");
  els.voiceToggleBtn.classList.toggle(
    "voice-busy",
    enabled && (voiceState === "listening" || voiceState === "speaking" || voiceState === "thinking")
  );
  els.voiceTalkBtn.classList.toggle("hidden", !enabled);
  els.voiceStopBtn.classList.toggle("hidden", !enabled);
}

async function loadVoiceStatus() {
  try {
    const info = await apiJson("/api/voice/status");
    renderVoiceState(info);
  } catch {
    renderVoiceState({ enabled: false, state: "disabled" });
  }
}

async function sendMessageText(text) {
  const trimmed = text.trim();
  if (!trimmed || state.busy || !state.ws || state.ws.readyState !== WebSocket.OPEN) {
    return;
  }
  if (!state.conversationId) {
    await startNewConversation();
  }
  appendMessage("user", trimmed);
  setBusy(true);
  state.ws.send(
    JSON.stringify({
      type: "chat",
      conversation_id: state.conversationId,
      message: trimmed,
    })
  );
}

els.form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const text = els.input.value;
  if (!text.trim()) {
    return;
  }
  els.input.value = "";
  await sendMessageText(text);
});

els.input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    els.form.requestSubmit();
  }
});

els.newChatBtn.addEventListener("click", startNewConversation);
els.showArchived.addEventListener("change", loadConversations);

els.tabChats.addEventListener("click", () => {
  els.tabChats.classList.add("active");
  els.tabMemories.classList.remove("active");
  els.chatsPanel.classList.remove("hidden");
  els.memoriesPanel.classList.add("hidden");
});

els.tabMemories.addEventListener("click", async () => {
  els.tabMemories.classList.add("active");
  els.tabChats.classList.remove("active");
  els.memoriesPanel.classList.remove("hidden");
  els.chatsPanel.classList.add("hidden");
  await loadMemories();
});

els.voiceToggleBtn.addEventListener("click", async () => {
  const currentlyOn = !els.voiceTalkBtn.classList.contains("hidden");
  try {
    const info = await apiJson("/api/voice/toggle", {
      method: "POST",
      body: JSON.stringify({ enabled: !currentlyOn }),
    });
    renderVoiceState(info);
  } catch (err) {
    appendMessage("error", `Voice error: ${err.message}`);
  }
});

els.voiceTalkBtn.addEventListener("click", async () => {
  try {
    const info = await apiJson("/api/voice/listen", { method: "POST" });
    renderVoiceState(info);
  } catch (err) {
    appendMessage("error", `Voice error: ${err.message}`);
  }
});

els.voiceStopBtn.addEventListener("click", async () => {
  const info = await apiJson("/api/voice/stop", { method: "POST" });
  renderVoiceState(info);
});

(async () => {
  await loadHealth();
  await loadVoiceStatus();
  await loadConversations();
  connectWebSocket();
})();
