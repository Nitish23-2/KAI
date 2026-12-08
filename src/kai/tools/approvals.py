import asyncio
import json
from dataclasses import dataclass
from typing import Any, Awaitable, Callable
from uuid import uuid4

from kai.tools.registry import ApprovalRequest, MAX_APPROVAL_WAIT_SECONDS


@dataclass
class PendingApproval:
    approval_id: str
    tool_name: str
    risk: str
    arguments: dict[str, Any]
    future: asyncio.Future[bool]


class ApprovalManager:
    """Async approval queue for non-terminal interfaces (Web UI, Voice)."""

    def __init__(self, timeout_seconds: float = MAX_APPROVAL_WAIT_SECONDS) -> None:
        self.timeout_seconds = timeout_seconds
        self._pending: dict[str, PendingApproval] = {}

    def list_pending(self) -> list[dict[str, Any]]:
        return [
            {
                "approval_id": item.approval_id,
                "tool_name": item.tool_name,
                "risk": item.risk,
                "arguments": item.arguments,
            }
            for item in self._pending.values()
        ]

    async def request_approval(
        self,
        request: ApprovalRequest,
        notify: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
    ) -> bool:
        loop = asyncio.get_running_loop()
        approval_id = str(uuid4())
        arguments = json.loads(request.arguments_json)
        future: asyncio.Future[bool] = loop.create_future()
        pending = PendingApproval(
            approval_id=approval_id,
            tool_name=request.tool_name,
            risk=request.risk.value,
            arguments=arguments,
            future=future,
        )
        self._pending[approval_id] = pending
        try:
            if notify is not None:
                await notify(
                    {
                        "type": "approval_request",
                        "approval_id": approval_id,
                        "tool_name": pending.tool_name,
                        "risk": pending.risk,
                        "arguments": pending.arguments,
                    }
                )
            decision = await asyncio.wait_for(future, timeout=self.timeout_seconds)
            return decision is True
        except (asyncio.TimeoutError, asyncio.CancelledError):
            return False
        finally:
            self._pending.pop(approval_id, None)

    def resolve(self, approval_id: str, approved: bool) -> bool:
        pending = self._pending.pop(approval_id, None)
        if pending is None or pending.future.done():
            return False
        pending.future.set_result(approved is True)
        return True
