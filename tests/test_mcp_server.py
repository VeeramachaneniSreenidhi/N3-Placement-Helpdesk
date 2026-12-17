"""MCP server wiring: 5 tools, no approve tool, full Claude flow, audit."""

import asyncio
import json
from pathlib import Path

import pytest

from src import approval
from src.mcp_tools import server as mcp_server

EXPECTED_TOOLS = {"search_policy", "get_drive", "make_prep_plan", "save_plan", "get_approval_status"}


@pytest.fixture
def paths(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp_server, "APPROVALS_PATH", tmp_path / "approvals.json")
    monkeypatch.setattr(mcp_server, "AUDIT_PATH", tmp_path / "audit.jsonl")
    monkeypatch.setattr(mcp_server, "PLANS_DIR", tmp_path / "plans")
    mcp_server._recent_calls.clear()
    return tmp_path


def test_exposes_exactly_five_tools_and_no_approval_tools():
    names = {tool.name for tool in asyncio.run(mcp_server.mcp.list_tools())}
    assert names == EXPECTED_TOOLS
    assert not names & {"approve", "reject"}


def test_search_policy_tool_says_idk_when_nothing_matches(paths):
    result = mcp_server.search_policy(query="Is there a gym membership for students?")
    assert result["results"] == []
    assert "I don't know" in result["instruction"]


def test_claude_flow_end_to_end_with_human_approval(paths):
    hits = mcp_server.search_policy(query="What is the minimum CGPA to register?")
    assert hits["results"][0]["doc_id"] == "POL-01"
    drive = mcp_server.get_drive(company="Sample Corp")[0]
    plan = mcp_server.make_prep_plan(target_role="Associate Software Engineer", weeks=4, drive_info=drive)

    first = mcp_server.save_plan(student_id="STU-101", plan_markdown=plan["plan_markdown"],
                                 citations=plan["citations"])
    assert first["saved"] is False
    assert mcp_server.get_approval_status(approval_id=first["approval_id"])["status"] == "PENDING"

    approval.approve(first["approval_id"], "Placement Officer",
                     path=paths / "approvals.json", audit_path=paths / "audit.jsonl")
    second = mcp_server.save_plan(student_id="STU-101", plan_markdown=plan["plan_markdown"],
                                  citations=plan["citations"], approval_id=first["approval_id"])
    assert second["saved"] is True
    assert (paths / "plans" / "STU-101.md").exists()

    tools_logged = [json.loads(l)["tool"] for l in (paths / "audit.jsonl").read_text().splitlines()]
    for name in ("mcp.search_policy", "mcp.get_drive", "mcp.make_prep_plan", "mcp.save_plan"):
        assert name in tools_logged
