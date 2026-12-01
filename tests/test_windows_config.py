import json
from pathlib import Path

import pytest

from kai.config import Settings
from kai.windows.config import (
    WindowsConfigError,
    load_windows_config,
)


def _write_config(
    tmp_path: Path,
    *,
    applications: dict[str, str] | None = None,
    roots: dict[str, str] | None = None,
    extra: dict[str, object] | None = None,
) -> Path:
    document: dict[str, object] = {
        "version": 1,
        "applications": applications or {},
        "roots": roots or {},
    }
    if extra:
        document.update(extra)
    config_path = tmp_path / "windows.json"
    config_path.write_text(json.dumps(document), encoding="utf-8")
    return config_path


def test_loads_valid_roots_and_exact_executable_paths(tmp_path: Path) -> None:
    root = tmp_path / "documents"
    root.mkdir()
    executable = tmp_path / "trusted.exe"
    executable.write_bytes(b"")
    config_path = _write_config(
        tmp_path,
        applications={"editor": str(executable)},
        roots={"documents": str(root)},
    )

    config = load_windows_config(config_path)

    assert config.applications == {"editor": executable.resolve()}
    assert config.roots == {"documents": root.resolve()}
    with pytest.raises(TypeError):
        config.roots["other"] = root


@pytest.mark.parametrize(
    ("document", "message"),
    [
        ('{"version":1,"version":1,"applications":{},"roots":{}}', "duplicate"),
        ('{"version":true,"applications":{},"roots":{}}', "version"),
        ('{"version":1,"applications":{},"roots":{},"extra":1}', "exactly"),
        ('{"version":1,"applications":{},"roots":{} }', "at least one"),
    ],
)
def test_rejects_invalid_configuration_documents(
    tmp_path: Path, document: str, message: str
) -> None:
    config_path = tmp_path / "windows.json"
    config_path.write_text(document, encoding="utf-8")

    with pytest.raises(WindowsConfigError, match=message):
        load_windows_config(config_path)


def test_rejects_non_absolute_roots_and_non_executable_application_targets(
    tmp_path: Path,
) -> None:
    relative_root_config = _write_config(tmp_path, roots={"data": "relative"})
    with pytest.raises(WindowsConfigError, match="absolute"):
        load_windows_config(relative_root_config)

    wrong_extension = tmp_path / "tool.txt"
    wrong_extension.write_text("", encoding="utf-8")
    wrong_extension_config = _write_config(
        tmp_path, applications={"tool": str(wrong_extension)}
    )

    with pytest.raises(WindowsConfigError, match=r"\.exe"):
        load_windows_config(wrong_extension_config)


def test_rejects_symlinked_configured_root(tmp_path: Path) -> None:
    actual_root = tmp_path / "actual"
    actual_root.mkdir()
    linked_root = tmp_path / "linked"
    try:
        linked_root.symlink_to(actual_root, target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink creation unavailable: {exc}")
    config_path = _write_config(tmp_path, roots={"data": str(linked_root)})

    with pytest.raises(WindowsConfigError, match="symlinks or reparse"):
        load_windows_config(config_path)


def test_rejects_reparse_components_when_protection_reports_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import kai.windows.config as windows_config

    root = tmp_path / "root"
    root.mkdir()
    config_path = _write_config(tmp_path, roots={"data": str(root)})
    monkeypatch.setattr(
        windows_config, "_is_link_or_reparse_point", lambda _: True
    )

    with pytest.raises(WindowsConfigError, match="symlinks or reparse"):
        load_windows_config(config_path)


def test_windows_config_environment_setting_is_optional_and_absolute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("KAI_WINDOWS_CONFIG_PATH", raising=False)
    assert Settings.from_env().windows_config_path is None

    config_path = tmp_path / "windows.json"
    monkeypatch.setenv("KAI_WINDOWS_CONFIG_PATH", str(config_path))
    assert Settings.from_env().windows_config_path == config_path

    monkeypatch.setenv("KAI_WINDOWS_CONFIG_PATH", "relative.json")
    with pytest.raises(ValueError, match="absolute"):
        Settings.from_env()
