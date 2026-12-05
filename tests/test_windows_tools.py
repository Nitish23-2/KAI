import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from kai.tools.registry import ApprovalPolicy, ToolRegistry, ToolRisk, ToolStatus
from kai.tools.windows import register_windows_tools
from kai.windows.config import WindowsConfig


def _build_registry(
    tmp_path: Path,
    *,
    with_app: bool = True,
    with_root: bool = True,
) -> tuple[ToolRegistry, Path, Path]:
    root = tmp_path / "approved"
    root.mkdir()
    executable = tmp_path / "trusted.exe"
    executable.write_bytes(b"")
    config = WindowsConfig(
        applications={"editor": executable.resolve()} if with_app else {},
        roots={"docs": root.resolve()} if with_root else {},
    )
    registry = ToolRegistry()
    register_windows_tools(registry, config)
    return registry, root, executable.resolve()


@pytest.mark.asyncio
async def test_launch_application_requires_approval_and_uses_no_shell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, _, executable = _build_registry(tmp_path)
    calls: list[tuple[list[str], bool]] = []

    def fake_popen(args, *, shell=True):
        calls.append((args, shell))
        return SimpleNamespace(pid=4321)

    monkeypatch.setattr("kai.windows.applications.subprocess.Popen", fake_popen)

    denied = await registry.execute(
        "launch_application", {"application_id": "editor"}, lambda *_: False
    )
    assert denied.status is ToolStatus.DENIED
    assert calls == []

    approved = await registry.execute(
        "launch_application", {"application_id": "editor"}, lambda *_: True
    )
    assert approved.succeeded
    payload = json.loads(approved.content)
    assert payload["result"]["launched"] is True
    assert payload["result"]["pid"] == 4321
    assert payload["result"]["executable_name"] == "trusted.exe"
    assert calls == [([str(executable)], False)]


@pytest.mark.asyncio
async def test_launch_application_rejects_unknown_alias_and_popen_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, _, _ = _build_registry(tmp_path)

    unknown = await registry.execute(
        "launch_application", {"application_id": "unknown"}, lambda *_: True
    )
    assert unknown.status is ToolStatus.EXECUTION_FAILURE
    assert "not in the allowlist" in unknown.content

    def failing_popen(*args, **kwargs):
        raise OSError("missing binary")

    monkeypatch.setattr("kai.windows.applications.subprocess.Popen", failing_popen)
    failed = await registry.execute(
        "launch_application", {"application_id": "editor"}, lambda *_: True
    )
    assert failed.status is ToolStatus.EXECUTION_FAILURE
    assert "Could not launch application" in failed.content


@pytest.mark.asyncio
async def test_list_directory_and_read_text_file(tmp_path: Path) -> None:
    registry, root, _ = _build_registry(tmp_path)
    (root / "notes.txt").write_text("Hello KAI", encoding="utf-8")
    (root / "sub").mkdir()

    listing = await registry.execute(
        "list_directory", {"root_id": "docs", "relative_path": ""}
    )
    assert listing.succeeded
    entries = json.loads(listing.content)["result"]["entries"]
    assert [(e["name"], e["type"]) for e in entries] == [
        ("notes.txt", "file"),
        ("sub", "directory"),
    ]

    reading = await registry.execute(
        "read_text_file",
        {"root_id": "docs", "relative_path": "notes.txt", "max_chars": 5},
    )
    assert reading.succeeded
    result = json.loads(reading.content)["result"]
    assert result["content"] == "Hello"
    assert result["truncated"] is True


@pytest.mark.asyncio
async def test_create_file_and_folder_require_approval_and_never_overwrite(
    tmp_path: Path,
) -> None:
    registry, root, _ = _build_registry(tmp_path)

    denied = await registry.execute(
        "create_file",
        {"root_id": "docs", "relative_path": "empty.txt"},
        lambda *_: False,
    )
    assert denied.status is ToolStatus.DENIED
    assert not (root / "empty.txt").exists()

    created_folder = await registry.execute(
        "create_folder",
        {"root_id": "docs", "relative_path": "projects"},
        lambda *_: True,
    )
    assert created_folder.succeeded
    assert (root / "projects").is_dir()

    created_file = await registry.execute(
        "create_file",
        {"root_id": "docs", "relative_path": "projects/draft.txt"},
        lambda *_: True,
    )
    assert created_file.succeeded
    assert (root / "projects" / "draft.txt").read_bytes() == b""

    duplicate = await registry.execute(
        "create_file",
        {"root_id": "docs", "relative_path": "projects/draft.txt"},
        lambda *_: True,
    )
    assert duplicate.status is ToolStatus.EXECUTION_FAILURE
    assert "already exists" in duplicate.content


@pytest.mark.asyncio
async def test_open_file_is_high_risk_and_uses_startfile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, root, _ = _build_registry(tmp_path)
    target = root / "resume.pdf"
    target.write_bytes(b"%PDF")
    opened_paths: list[str] = []

    monkeypatch.setattr(
        "kai.windows.files.os.startfile",
        lambda path: opened_paths.append(path),
        raising=False,
    )

    tool = registry._tools["open_file"]
    assert tool.risk is ToolRisk.HIGH
    assert tool.approval_policy is ApprovalPolicy.ALWAYS

    denied = await registry.execute(
        "open_file",
        {"root_id": "docs", "relative_path": "resume.pdf"},
        lambda *_: False,
    )
    assert denied.status is ToolStatus.DENIED
    assert opened_paths == []

    approved = await registry.execute(
        "open_file",
        {"root_id": "docs", "relative_path": "resume.pdf"},
        lambda *_: True,
    )
    assert approved.succeeded
    assert opened_paths == [str(target.resolve())]


@pytest.mark.asyncio
async def test_copy_move_rename_prevent_overwrites_and_reject_bad_names(
    tmp_path: Path,
) -> None:
    registry, root, _ = _build_registry(tmp_path)
    (root / "a.txt").write_text("alpha", encoding="utf-8")
    (root / "existing.txt").write_text("keep", encoding="utf-8")

    copied = await registry.execute(
        "copy_file",
        {
            "root_id": "docs",
            "source_relative_path": "a.txt",
            "destination_relative_path": "b.txt",
        },
        lambda *_: True,
    )
    assert copied.succeeded
    assert (root / "b.txt").read_text(encoding="utf-8") == "alpha"

    overwrite_copy = await registry.execute(
        "copy_file",
        {
            "root_id": "docs",
            "source_relative_path": "a.txt",
            "destination_relative_path": "existing.txt",
        },
        lambda *_: True,
    )
    assert overwrite_copy.status is ToolStatus.EXECUTION_FAILURE
    assert (root / "existing.txt").read_text(encoding="utf-8") == "keep"

    renamed = await registry.execute(
        "rename_file",
        {
            "root_id": "docs",
            "source_relative_path": "b.txt",
            "new_name": "c.txt",
        },
        lambda *_: True,
    )
    assert renamed.succeeded
    assert not (root / "b.txt").exists()
    assert (root / "c.txt").read_text(encoding="utf-8") == "alpha"

    bad_rename = await registry.execute(
        "rename_file",
        {
            "root_id": "docs",
            "source_relative_path": "c.txt",
            "new_name": "sub/d.txt",
        },
        lambda *_: True,
    )
    assert bad_rename.status is ToolStatus.EXECUTION_FAILURE

    (root / "archive").mkdir()
    moved = await registry.execute(
        "move_file",
        {
            "root_id": "docs",
            "source_relative_path": "c.txt",
            "destination_relative_path": "archive/c.txt",
        },
        lambda *_: True,
    )
    assert moved.succeeded
    assert not (root / "c.txt").exists()
    assert (root / "archive" / "c.txt").read_text(encoding="utf-8") == "alpha"


@pytest.mark.asyncio
async def test_windows_tools_reject_traversal_and_unknown_root(
    tmp_path: Path,
) -> None:
    registry, _, _ = _build_registry(tmp_path)

    traversal = await registry.execute(
        "read_text_file",
        {"root_id": "docs", "relative_path": "../secret.txt"},
    )
    assert traversal.status is ToolStatus.EXECUTION_FAILURE

    unknown_root = await registry.execute(
        "list_directory",
        {"root_id": "other", "relative_path": ""},
    )
    assert unknown_root.status is ToolStatus.EXECUTION_FAILURE
