import hashlib
import json
from collections import deque
from typing import Any


class LoopGuard:
    """Detect repeated identical tool calls or A-B-A-B ping-pong cycles."""

    def __init__(
        self,
        max_identical_calls: int = 3,
        ping_pong_window: int = 6,
    ) -> None:
        self.max_identical_calls = max_identical_calls
        self.ping_pong_window = ping_pong_window
        self._call_counts: dict[str, int] = {}
        self._tool_sequence: deque[str] = deque(maxlen=ping_pong_window)

    def check(self, tool_name: str, arguments: dict[str, Any]) -> str | None:
        """Return a block reason if a degenerate loop is detected, else None."""
        canonical_args = json.dumps(
            arguments, ensure_ascii=True, sort_keys=True, separators=(",", ":")
        )
        call_hash = hashlib.sha256(
            f"{tool_name}:{canonical_args}".encode("utf-8")
        ).hexdigest()
        count = self._call_counts.get(call_hash, 0) + 1
        self._call_counts[call_hash] = count
        if count > self.max_identical_calls:
            return (
                f"Repeated identical call to '{tool_name}' "
                f"({count} times; limit {self.max_identical_calls})."
            )

        self._tool_sequence.append(tool_name)
        if len(self._tool_sequence) >= 4:
            seq = list(self._tool_sequence)
            if (
                seq[-1] == seq[-3]
                and seq[-2] == seq[-4]
                and seq[-1] != seq[-2]
            ):
                return (
                    f"Ping-pong tool loop detected between "
                    f"'{seq[-2]}' and '{seq[-1]}'."
                )
        return None
