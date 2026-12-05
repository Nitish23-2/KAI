import json

from kai.ai.ollama import OllamaMessage
from kai.config import Settings
from kai.interfaces import cli
from kai.interfaces.cli import _confirm_action
from kai.tools.registry import ApprovalRequest, ToolRisk


def test_approval_prompt_shows_tool_risk_and_exact_arguments(
    monkeypatch, capsys
) -> None:
    arguments_json = '{"url":"https://example.com/"}'
    monkeypatch.setattr("builtins.input", lambda _: "yes")

    approved = _confirm_action(
        ApprovalRequest(
            tool_name="open_website",
            risk=ToolRisk.MODERATE,
            arguments_json=arguments_json,
        )
    )

    output = capsys.readouterr().out
    assert approved
    assert "open_website" in output
    assert "moderate" in output
    assert json.dumps(
        json.loads(arguments_json), ensure_ascii=True, indent=2
    ) in output


def test_approval_prompt_defaults_to_deny(monkeypatch) -> None:
    monkeypatch.setattr("builtins.input", lambda _: "")

    approved = _confirm_action(
        ApprovalRequest(
            tool_name="delete_memory",
            risk=ToolRisk.HIGH,
            arguments_json='{"memory_id":"memory-1"}',
        )
    )

    assert not approved


def test_cli_prints_final_content_but_never_separate_thinking(
    tmp_path, monkeypatch, capsys
) -> None:
    private_thought = "private-cli-thinking-sentinel"

    class FakeSettings:
        @classmethod
        def from_env(cls):
            return Settings(database_path=tmp_path / "kai.db")

    class FakeOllamaClient:
        def __init__(self, *args):
            pass

        async def ensure_model_available(self):
            return None

        async def chat(self, messages, tools):
            return OllamaMessage(
                role="assistant",
                content="Hello from KAI.",
                thinking=private_thought,
            )

    user_inputs = iter(["Hi", "/exit"])
    monkeypatch.setattr(cli, "Settings", FakeSettings)
    monkeypatch.setattr(cli, "OllamaClient", FakeOllamaClient)
    monkeypatch.setattr("builtins.input", lambda _: next(user_inputs))

    exit_code = cli.asyncio.run(cli._run())

    output = capsys.readouterr().out
    assert exit_code == 0
    assert "Hello from KAI." in output
    assert private_thought not in output


def test_cli_fails_closed_on_invalid_windows_config(
    tmp_path, monkeypatch, capsys
) -> None:
    bad_config = tmp_path / "bad_windows.json"
    bad_config.write_text('{"version": 2}', encoding="utf-8")

    class FakeSettings:
        @classmethod
        def from_env(cls):
            return Settings(
                database_path=tmp_path / "kai.db",
                windows_config_path=bad_config,
            )

    monkeypatch.setattr(cli, "Settings", FakeSettings)
    exit_code = cli.asyncio.run(cli._run())

    output = capsys.readouterr().out
    assert exit_code == 2
    assert "Cannot load Windows configuration" in output
