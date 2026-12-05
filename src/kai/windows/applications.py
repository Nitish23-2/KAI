import subprocess
from pathlib import Path
from typing import Any

from kai.windows.config import WindowsConfig, WindowsConfigError, _check_path_components


def launch_application(
    config: WindowsConfig, application_id: str
) -> dict[str, Any]:
    """Launch an allowlisted executable by configured alias without a shell."""
    executable = config.applications.get(application_id)
    if executable is None:
        raise WindowsConfigError(
            f"Application '{application_id}' is not in the allowlist."
        )

    canonical_executable: Path = _check_path_components(executable)
    if (
        canonical_executable.suffix.casefold() != ".exe"
        or not canonical_executable.is_file()
    ):
        raise WindowsConfigError(
            f"Configured application '{application_id}' is not a valid executable."
        )

    try:
        process = subprocess.Popen([str(canonical_executable)], shell=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(
            f"Could not launch application '{application_id}': {exc}"
        ) from exc

    return {
        "launched": True,
        "application_id": application_id,
        "executable_name": canonical_executable.name,
        "pid": process.pid,
    }
