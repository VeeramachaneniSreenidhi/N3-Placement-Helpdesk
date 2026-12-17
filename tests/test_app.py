"""Streamlit UI: ask, plan, approval locked to the configured approver + PIN."""

import pytest
from streamlit.testing.v1 import AppTest

from src import approval

from pathlib import Path

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("HELPDESK_APPROVALS", str(tmp_path / "approvals.json"))
    monkeypatch.setenv("HELPDESK_AUDIT", str(tmp_path / "audit.jsonl"))
    monkeypatch.setenv("HELPDESK_PLANS", str(tmp_path / "plans"))
    monkeypatch.setenv("MIGRATION_APPROVER", "Placement Officer")
    monkeypatch.setenv("MIGRATION_APPROVER_PIN", "2468")
    return tmp_path


def _app():
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    return at


def _button(at, key):
    return at.button(key=key)


def _pending_id(env):
    return approval.list_requests("save_plan", path=env / "approvals.json")[0]["id"]


def test_app_starts(env):
    at = _app()
    assert not at.exception


def test_ask_answers_with_citation_and_says_idk(env):
    at = _app()
    at.text_input(key="question").input("How many active backlogs are allowed?").run()
    _button(at, "ask").click().run()
    assert any("2 active backlogs" in s.value for s in at.success)
    at.text_input(key="question").input("Is there free accommodation for outstation interviews?").run()
    _button(at, "ask").click().run()
    assert any("I don't know" in w.value for w in at.warning)


def test_wrong_person_cannot_approve_and_right_person_can_save(env):
    at = _app()
    at.text_input(key="student_id").input("STU-101").run()
    _button(at, "make_plan").click().run()
    _button(at, "request_save").click().run()
    req = _pending_id(env)

    at.text_input(key="approver").input("Some Student").run()
    at.text_input(key="approver_pin").input("2468").run()
    _button(at, f"approve_{req}").click().run()
    assert any("Not allowed" in e.value for e in at.error)
    assert approval.get(req, env / "approvals.json")["status"] == "PENDING"

    at.text_input(key="approver").input("Placement Officer").run()
    _button(at, f"approve_{req}").click().run()
    assert approval.get(req, env / "approvals.json")["status"] == "APPROVED"

    _button(at, "save_plan").click().run()
    assert (env / "plans" / "STU-101.md").exists()
