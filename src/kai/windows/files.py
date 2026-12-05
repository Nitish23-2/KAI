import os
import shutil
from pathlib import Path
from typing import Any

from kai.windows.config import (
    WindowsConfig,
    WindowsConfigError,
    _is_link_or_reparse_point,
)
from kai.windows.path_guard import (
    _validate_relative_components,
    resolve_root_relative_path,
)

MAX_TEXT_READ_BYTES = 512 * 1024


def _resolve_root(config: WindowsConfig, root_id: str) -> Path:
    root = config.roots.get(root_id)
    if root is None:
        raise WindowsConfigError(
            f"Root '{root_id}' is not in the configured roots."
        )
    return root


def _ensure_regular_file(path: Path, label: str) -> os.stat_result:
    try:
        path_stat = path.lstat()
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"{label} does not exist.") from exc
    if _is_link_or_reparse_point(path_stat):
        raise WindowsConfigError(
            f"{label} cannot be a symlink or reparse point."
        )
    if not path.is_file():
        raise ValueError(f"{label} must be a regular file.")
    return path_stat


def _prepare_new_destination(
    root: Path, relative_path: str, label: str = "Destination"
) -> Path:
    if not relative_path:
        raise WindowsConfigError(f"{label} path cannot be empty.")
    target = resolve_root_relative_path(root, relative_path, allow_missing=True)
    parent = target.parent
    if not parent.exists() or not parent.is_dir():
        raise FileNotFoundError(f"{label} parent directory does not exist.")
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"{label} already exists.")
    return target


def list_directory(
    config: WindowsConfig,
    root_id: str,
    relative_path: str = "",
    limit: int = 50,
) -> dict[str, Any]:
    """List immediate entries inside a configured root directory."""
    if not 1 <= limit <= 200:
        raise ValueError("Directory listing limit must be between 1 and 200.")
    root = _resolve_root(config, root_id)
    directory = resolve_root_relative_path(
        root, relative_path, allow_missing=False
    )
    if not directory.is_dir():
        raise ValueError("Requested path is not a directory.")

    entries: list[dict[str, Any]] = []
    truncated = False
    with os.scandir(directory) as scan:
        items = sorted(scan, key=lambda entry: entry.name.casefold())
        for entry in items:
            if len(entries) >= limit:
                truncated = True
                break
            entry_stat = entry.stat(follow_symlinks=False)
            if _is_link_or_reparse_point(entry_stat):
                entry_type = "link"
            elif entry.is_dir(follow_symlinks=False):
                entry_type = "directory"
            elif entry.is_file(follow_symlinks=False):
                entry_type = "file"
            else:
                entry_type = "other"
            item: dict[str, Any] = {"name": entry.name, "type": entry_type}
            if entry_type == "file":
                item["size_bytes"] = entry_stat.st_size
            entries.append(item)

    return {
        "root_id": root_id,
        "relative_path": relative_path,
        "entries": entries,
        "truncated": truncated,
    }


def read_text_file(
    config: WindowsConfig,
    root_id: str,
    relative_path: str,
    max_chars: int = 20_000,
) -> dict[str, Any]:
    """Read bounded UTF-8 text from an existing file under a configured root."""
    if not relative_path:
        raise WindowsConfigError("File path cannot be empty.")
    if not 1 <= max_chars <= 50_000:
        raise ValueError("max_chars must be between 1 and 50000.")

    root = _resolve_root(config, root_id)
    target = resolve_root_relative_path(root, relative_path, allow_missing=False)
    file_stat = _ensure_regular_file(target, "Requested file")
    if file_stat.st_size > MAX_TEXT_READ_BYTES:
        raise ValueError(
            f"File exceeds the {MAX_TEXT_READ_BYTES} byte read limit."
        )

    try:
        raw_text = target.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("File is not valid UTF-8 text.") from exc

    truncated = len(raw_text) > max_chars
    content = raw_text[:max_chars] if truncated else raw_text
    return {
        "root_id": root_id,
        "relative_path": relative_path,
        "content": content,
        "truncated": truncated,
    }


def create_file(
    config: WindowsConfig, root_id: str, relative_path: str
) -> dict[str, Any]:
    """Create a new empty file under a configured root without overwriting."""
    root = _resolve_root(config, root_id)
    target = _prepare_new_destination(root, relative_path, label="Target file")
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    fd = os.open(target, flags)
    os.close(fd)
    return {
        "created": True,
        "root_id": root_id,
        "relative_path": relative_path,
    }


def create_folder(
    config: WindowsConfig, root_id: str, relative_path: str
) -> dict[str, Any]:
    """Create a single new folder under a configured root without parents."""
    root = _resolve_root(config, root_id)
    target = _prepare_new_destination(root, relative_path, label="Target folder")
    target.mkdir(parents=False, exist_ok=False)
    return {
        "created": True,
        "root_id": root_id,
        "relative_path": relative_path,
    }


def open_file(
    config: WindowsConfig, root_id: str, relative_path: str
) -> dict[str, Any]:
    """Open an existing file under a configured root with Windows association."""
    if not relative_path:
        raise WindowsConfigError("File path cannot be empty.")
    root = _resolve_root(config, root_id)
    target = resolve_root_relative_path(root, relative_path, allow_missing=False)
    _ensure_regular_file(target, "Target file")
    startfile = getattr(os, "startfile", None)
    if startfile is None:
        raise RuntimeError(
            "Opening files by association is only supported on Windows."
        )
    startfile(str(target))
    return {
        "opened": True,
        "root_id": root_id,
        "relative_path": relative_path,
    }


def copy_file(
    config: WindowsConfig,
    root_id: str,
    source_relative_path: str,
    destination_relative_path: str,
) -> dict[str, Any]:
    """Copy a regular file within a configured root without overwriting."""
    if not source_relative_path:
        raise WindowsConfigError("Source path cannot be empty.")
    root = _resolve_root(config, root_id)
    source = resolve_root_relative_path(
        root, source_relative_path, allow_missing=False
    )
    _ensure_regular_file(source, "Source file")
    destination = _prepare_new_destination(
        root, destination_relative_path, label="Destination file"
    )

    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    fd = os.open(destination, flags)
    try:
        with os.fdopen(fd, "wb") as dst_handle, source.open("rb") as src_handle:
            shutil.copyfileobj(src_handle, dst_handle)
    except Exception:
        try:
            destination.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    return {
        "copied": True,
        "root_id": root_id,
        "source_relative_path": source_relative_path,
        "destination_relative_path": destination_relative_path,
    }


def move_file(
    config: WindowsConfig,
    root_id: str,
    source_relative_path: str,
    destination_relative_path: str,
) -> dict[str, Any]:
    """Move a regular file within a configured root without overwriting."""
    if not source_relative_path:
        raise WindowsConfigError("Source path cannot be empty.")
    root = _resolve_root(config, root_id)
    source = resolve_root_relative_path(
        root, source_relative_path, allow_missing=False
    )
    _ensure_regular_file(source, "Source file")
    destination = _prepare_new_destination(
        root, destination_relative_path, label="Destination file"
    )

    try:
        os.link(source, destination)
    except OSError:
        if destination.exists() or destination.is_symlink():
            raise FileExistsError("Destination file already exists.")
        os.rename(source, destination)
    else:
        source.unlink()

    return {
        "moved": True,
        "root_id": root_id,
        "source_relative_path": source_relative_path,
        "destination_relative_path": destination_relative_path,
    }


def rename_file(
    config: WindowsConfig,
    root_id: str,
    source_relative_path: str,
    new_name: str,
) -> dict[str, Any]:
    """Rename a regular file in-place within its parent folder."""
    components = _validate_relative_components(new_name)
    if len(components) != 1:
        raise WindowsConfigError(
            "new_name must be a single file name without directory separators."
        )
    source_components = _validate_relative_components(source_relative_path)
    if not source_components:
        raise WindowsConfigError("Source path cannot be empty.")
    destination_relative_path = "/".join((*source_components[:-1], components[0]))
    result = move_file(
        config, root_id, source_relative_path, destination_relative_path
    )
    return {
        "renamed": True,
        "root_id": root_id,
        "source_relative_path": source_relative_path,
        "destination_relative_path": result["destination_relative_path"],
    }
