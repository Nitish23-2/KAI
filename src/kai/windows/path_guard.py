import os
import re
from pathlib import Path

from kai.windows.config import (
    WindowsConfigError,
    _check_path_components,
    _is_link_or_reparse_point,
)


_INVALID_WINDOWS_COMPONENTS = re.compile(r'[<>:"|?*\x00]')
_RESERVED_WINDOWS_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{number}" for number in range(1, 10)),
    *(f"LPT{number}" for number in range(1, 10)),
}


def _validate_relative_components(relative_path: str) -> tuple[str, ...]:
    if not isinstance(relative_path, str):
        raise WindowsConfigError("Root-relative path must be a string.")
    if relative_path == "":
        return ()
    if len(relative_path) > 1024:
        raise WindowsConfigError("Root-relative path exceeds 1024 characters.")
    if relative_path.startswith(("/", "\\")):
        raise WindowsConfigError("Root-relative paths cannot be absolute.")

    components = tuple(re.split(r"[\\/]", relative_path))
    for component in components:
        stem = component.split(".", 1)[0].rstrip(" .").upper()
        if (
            not component
            or len(component) > 255
            or component in {".", ".."}
            or component.endswith((" ", "."))
            or _INVALID_WINDOWS_COMPONENTS.search(component)
            or stem in _RESERVED_WINDOWS_NAMES
        ):
            raise WindowsConfigError("Root-relative path is invalid.")
    return components


def resolve_root_relative_path(
    root: Path, relative_path: str, *, allow_missing: bool = True
) -> Path:
    """Resolve a bounded relative path under a configured, trusted root.

    Ordinary path checks are not race-free. Callers must only use trusted
    directories and must not treat this as protection from concurrent local
    filesystem changes.
    """
    canonical_root = _check_path_components(root)
    if not canonical_root.is_dir():
        raise WindowsConfigError("Configured root is not a directory.")

    components = _validate_relative_components(relative_path)
    candidate = canonical_root.joinpath(*components)
    try:
        candidate_text = os.path.normcase(str(candidate.resolve(strict=False)))
    except (OSError, RuntimeError) as exc:
        raise WindowsConfigError(
            "Requested path could not be resolved safely."
        ) from exc
    root_text = os.path.normcase(str(canonical_root))
    try:
        if os.path.commonpath((root_text, candidate_text)) != root_text:
            raise WindowsConfigError("Path is outside its configured root.")
    except ValueError as exc:
        raise WindowsConfigError("Path is outside its configured root.") from exc

    current = canonical_root
    for component in components:
        current = current / component
        try:
            component_stat = current.lstat()
        except FileNotFoundError:
            if not allow_missing:
                raise WindowsConfigError("Requested path does not exist.")
            continue
        except OSError as exc:
            raise WindowsConfigError(
                "Requested path could not be inspected safely."
            ) from exc

        if _is_link_or_reparse_point(component_stat):
            raise WindowsConfigError(
                "Paths cannot traverse symlinks or reparse points."
            )
        try:
            resolved_component = current.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise WindowsConfigError(
                "Requested path could not be resolved safely."
            ) from exc
        if not resolved_component.is_relative_to(canonical_root):
            raise WindowsConfigError("Path is outside its configured root.")

    return candidate
