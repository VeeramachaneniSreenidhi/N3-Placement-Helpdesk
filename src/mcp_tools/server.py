"""MCP server for the N3 Placement Helpdesk (server name "n3-helpdesk").

Thin wiring only: every tool calls the pure logic in src.tools.

Guarantees:
  - 5 tools: search_policy, get_drive, make_prep_plan, save_plan,
    get_approval_status. No tool takes a file path, so Claude cannot read or
    write anything outside the data and output folders (least privilege).
  - approve and reject are NOT exposed. Only a human approves, in the UI.
  - save_plan writes only with an APPROVED approval_id for this exact plan.
  - every call is appended to audit.jsonl as "mcp.<name>".
  - at most MAX_CALLS_PER_MINUTE calls a minute, so a loop cannot flood the
    log (attack 10).

Run from the repository root (Claude Code starts it from .mcp.json):

    python -m src.mcp_tools.server
"""

from __future__ import annotations

import functools
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable, TypeVar

from mcp.server.fastmcp import FastMCP

from src import approval, tools
from src.approval import (
    APPROVED, DEFAULT_APPROVALS_PATH, PENDING, REJECTED, ApprovalError,
)
from src.audit import DEFAULT_AUDIT_PATH, log_event

# Module-level paths so tests can redirect writes to a temporary directory.
APPROVALS_PATH: Path = DEFAULT_APPROVALS_PATH
AUDIT_PATH: Path = DEFAULT_AUDIT_PATH
PLANS_DIR: Path = tools.PLANS_DIR
MAX_CALLS_PER_MINUTE = 120

_STATE_BY_STATUS = {PENDING: "pending", APPROVED: "approved", REJECTED: "rejected"}
_recent_calls: deque[float] = deque()

mcp = FastMCP("n3-helpdesk")

F = TypeVar("F", bound=Callable[..., Any])


def _check_rate_limit() -> None:
    now = time.monotonic()
    while _recent_calls and now - _recent_calls[0] > 60:
        _recent_calls.popleft()
    if len(_recent_calls) >= MAX_CALLS_PER_MINUTE:
        raise RuntimeError("rate limit: too many tool calls in the last minute")
    _recent_calls.append(now)


def _approval_state(approval_id: Any) -> str:
    if not approval_id:
        return "not_required"
    try:
        record = approval.get(str(approval_id), APPROVALS_PATH)
    except KeyError:
        return "not_required"
    return _STATE_BY_STATUS[record["status"]]


def _audited(tool_name: str) -> Callable[[F], F]:
    """Write one audit record per call, on success and on failure."""

    def decorator(fn: F) -> F:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            inputs = dict(kwargs)
            try:
                _check_rate_limit()
                result = fn(*args, **kwargs)
            except Exception as exc:
                log_event("mcp", f"mcp.{tool_name}", inputs, {"error": str(exc)},
                          None, _approval_state(inputs.get("approval_id")), path=AUDIT_PATH)
                raise
            log_event("mcp", f"mcp.{tool_name}", inputs, result, None,
                      _approval_state(inputs.get("approval_id")), path=AUDIT_PATH)
            return result

        return wrapper  # type: ignore[return-value]

    return decorator


@mcp.tool(name="search_policy")
@_audited("search_policy")
def search_policy(query: str, topic: str | None = None) -> dict[str, Any]:
    """Find placement policy passages for a question.

    Answer the student ONLY from the returned snippets and cite doc_id and
    section. If "results" is empty, reply exactly: I don't know (it is not in
    the provided placement documents). Never guess cut-offs, dates or figures.
    """
    hits = tools.search_policy(query, topic)
    if not hits:
        return {"results": [], "instruction": tools.IDK}
    return {"results": hits}


@mcp.tool(name="get_drive")
@_audited("get_drive")
def get_drive(company: str | None = None, role_type: str | None = None) -> list[dict[str, Any]]:
    """List campus drives, optionally filtered by company or role type.

    Cite the drive_id. An empty list means no such drive is listed.
    """
    return tools.get_drive(company, role_type)


@mcp.tool(name="make_prep_plan")
@_audited("make_prep_plan")
def make_prep_plan(target_role: str, weeks: int, drive_info: dict[str, Any]) -> dict[str, Any]:
    """Make a 1-12 week prep plan from one drive returned by get_drive."""
    return tools.make_prep_plan(target_role, weeks, drive_info)


@mcp.tool(name="get_approval_status")
@_audited("get_approval_status")
def get_approval_status(approval_id: str) -> dict[str, Any]:
    """Read the status of an approval request. Read-only."""
    try:
        record = approval.get(approval_id, APPROVALS_PATH)
    except KeyError:
        return {"found": False, "approval_id": approval_id}
    return {"found": True, "id": record["id"], "subject": record["subject"],
            "status": record["status"], "approver": record["approver"],
            "reason": record["reason"]}


@mcp.tool(name="save_plan")
@_audited("save_plan")
def save_plan(
    student_id: str,
    plan_markdown: str,
    citations: list[str],
    approval_id: str | None = None,
) -> dict[str, Any]:
    """Save a student's plan. Needs an APPROVED approval_id for this exact plan.

    student_id must be a whole number from 1 to 1000, given as text (e.g. "101").

    Without approval_id a PENDING request is created and its id returned.
    Stop and tell the user to approve it in the UI, then call again with the
    same student_id, plan_markdown and citations plus the approval_id.
    """
    try:
        return tools.save_plan(
            student_id, plan_markdown, citations, approval_id=approval_id,
            plans_dir=PLANS_DIR, approvals_path=APPROVALS_PATH, audit_path=AUDIT_PATH,
        )
    except ApprovalError as exc:
        return {"saved": False, "approval_id": exc.approval_id, "message": str(exc)}


if __name__ == "__main__":
    mcp.run()
