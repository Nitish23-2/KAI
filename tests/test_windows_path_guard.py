from pathlib import Path

import pytest

from kai.windows.config import WindowsConfigError
from kai.windows.path_guard import resolve_root_relative_path


def test_resolves_nested_relative_path_and_root_itself(tmp_path: Path) -> None:
    root = tmp_path / "approved"
    root.mkdir()

    assert resolve_root_relative_path(root, "notes/today.txt") == (
        root / "notes" / "today.txt"
    )
    assert resolve_root_relative_path(root, "") == root


@pytest.mark.parametrize(
    "relative_path",
    [
        "../outside.txt",
        "folder/../../outside.txt",
        "/absolute.txt",
        "\\absolute.txt",
        "C:\\outside.txt",
        "folder:stream",
        "NUL.txt",
        "trailing-dot.",
        "double//separator.txt",
    ],
)
def test_rejects_unsafe_root_relative_paths(
    tmp_path: Path, relative_path: str
) -> None:
    root = tmp_path / "approved"
    root.mkdir()

    with pytest.raises(WindowsConfigError):
        resolve_root_relative_path(root, relative_path)


def test_rejects_symlink_escape(tmp_path: Path) -> None:
    root = tmp_path / "approved"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    link = root / "linked"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink creation unavailable: {exc}")

    with pytest.raises(WindowsConfigError, match="outside|symlinks"):
        resolve_root_relative_path(root, "linked/secret.txt")


def test_rejects_reparse_components_when_protection_reports_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import kai.windows.path_guard as path_guard

    root = tmp_path / "approved"
    root.mkdir()
    (root / "existing").mkdir()
    monkeypatch.setattr(path_guard, "_is_link_or_reparse_point", lambda _: True)

    with pytest.raises(WindowsConfigError, match="symlinks or reparse"):
        resolve_root_relative_path(root, "existing/file.txt")
