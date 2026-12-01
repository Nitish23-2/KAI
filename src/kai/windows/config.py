import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping


_IDENTIFIER_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
_CONFIG_KEYS = {"version", "applications", "roots"}


class WindowsConfigError(ValueError):
    """Raised when the opt-in Windows configuration is unsafe or invalid."""


@dataclass(frozen=True)
class WindowsConfig:
    applications: Mapping[str, Path]
    roots: Mapping[str, Path]


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise WindowsConfigError("Configuration contains a duplicate key.")
        result[key] = value
    return result


def _has_reparse_attribute(path_stat: os.stat_result) -> bool:
    if os.name == "nt" and not hasattr(path_stat, "st_file_attributes"):
        return True
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    attributes = getattr(path_stat, "st_file_attributes", 0)
    return bool(attributes & reparse_flag)


def _check_path_components(path: Path) -> Path:
    if not path.is_absolute():
        raise WindowsConfigError("Configured paths must be absolute.")
    if ".." in path.parts:
        raise WindowsConfigError("Configured paths cannot contain traversal.")
    if os.name == "nt" and str(path).startswith("\\\\"):
        raise WindowsConfigError("Configured paths must be local paths.")

    current = Path(path.anchor)
    if not current.exists():
        raise WindowsConfigError("Configured path has an unavailable root.")
    try:
        anchor_stat = current.lstat()
    except OSError as exc:
        raise WindowsConfigError(
            "Configured path root could not be inspected safely."
        ) from exc
    if _is_link_or_reparse_point(anchor_stat):
        raise WindowsConfigError(
            "Configured paths cannot contain symlinks or reparse points."
        )

    for part in path.parts[1:]:
        current = current / part
        try:
            component_stat = current.lstat()
        except OSError as exc:
            raise WindowsConfigError(
                "Configured path contains an unavailable component."
            ) from exc
        if _is_link_or_reparse_point(component_stat):
            raise WindowsConfigError(
                "Configured paths cannot contain symlinks or reparse points."
            )

    try:
        return path.resolve(strict=True)
    except OSError as exc:
        raise WindowsConfigError("Configured path cannot be resolved.") from exc


def _is_link_or_reparse_point(path_stat: os.stat_result) -> bool:
    return stat.S_ISLNK(path_stat.st_mode) or _has_reparse_attribute(path_stat)


def _read_path_map(
    value: Any, *, name: str, expected_kind: str
) -> dict[str, Path]:
    if not isinstance(value, dict):
        raise WindowsConfigError(f"'{name}' must be an object.")

    paths: dict[str, Path] = {}
    for identifier, configured_path in value.items():
        if (
            not isinstance(identifier, str)
            or not _IDENTIFIER_PATTERN.fullmatch(identifier)
        ):
            raise WindowsConfigError(
                f"'{name}' contains an invalid identifier."
            )
        if not isinstance(configured_path, str) or not configured_path.strip():
            raise WindowsConfigError(
                f"'{name}.{identifier}' must be a non-empty path string."
            )
        path = Path(configured_path)
        canonical_path = _check_path_components(path)

        if expected_kind == "directory" and not canonical_path.is_dir():
            raise WindowsConfigError(
                f"'{name}.{identifier}' must point to a directory."
            )
        if expected_kind == "executable":
            if path.suffix.casefold() != ".exe":
                raise WindowsConfigError(
                    f"'{name}.{identifier}' must point to an .exe file."
                )
            if not canonical_path.is_file():
                raise WindowsConfigError(
                    f"'{name}.{identifier}' must point to a file."
                )
        paths[identifier] = canonical_path
    return paths


def load_windows_config(config_path: Path) -> WindowsConfig:
    """Load strict version-1 configuration from an absolute local JSON file."""
    try:
        canonical_config_path = _check_path_components(config_path)
        if not canonical_config_path.is_file():
            raise WindowsConfigError("Configuration path must be a file.")
        if canonical_config_path.stat().st_size > 1024 * 1024:
            raise WindowsConfigError("Windows configuration exceeds 1 MiB.")
        raw = canonical_config_path.read_text(encoding="utf-8")
        document = json.loads(raw, object_pairs_hook=_reject_duplicate_keys)
    except WindowsConfigError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise WindowsConfigError(
            "Windows configuration could not be read as valid UTF-8 JSON."
        ) from exc

    if not isinstance(document, dict) or set(document) != _CONFIG_KEYS:
        raise WindowsConfigError(
            "Configuration must contain exactly version, applications, and roots."
        )
    if type(document["version"]) is not int or document["version"] != 1:
        raise WindowsConfigError("Configuration version must be 1.")

    applications = _read_path_map(
        document["applications"],
        name="applications",
        expected_kind="executable",
    )
    roots = _read_path_map(
        document["roots"], name="roots", expected_kind="directory"
    )
    if not applications and not roots:
        raise WindowsConfigError(
            "Configuration must define at least one application or root."
        )

    return WindowsConfig(
        applications=MappingProxyType(applications),
        roots=MappingProxyType(roots),
    )
