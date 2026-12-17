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
    assert any("POL-01" in s.value for s in at.success)
    assert any("2 active backlogs" in m.value for m in at.markdown)
    at.text_input(key="question").input("Is there free accommodation for outstation interviews?").run()
    _button(at, "ask").click().run()
    assert any("I don't know" in w.value for w in at.warning)


def test_wrong_person_cannot_approve_and_right_person_can_save(env):
    at = _app()
    at.text_input(key="student_id").input("101").run()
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
    assert (env / "plans" / "101.md").exists()


def test_wrong_pin_is_flagged_immediately(env):
    at = _app()
    at.text_input(key="approver").input("Placement Officer").run()
    at.text_input(key="approver_pin").input("0000").run()
    assert any("does not match" in e.value for e in at.error)
    at.text_input(key="approver_pin").input("2468").run()
    assert any("Signed in as approver" in s.value for s in at.success)


def test_invalid_student_id_blocks_plan(env):
    at = _app()
    at.text_input(key="student_id").input("../../etc").run()
    assert any("Student ID" in e.value for e in at.error)
    at.button(key="make_plan").click().run()
    assert "plan" not in at.session_state
    at.text_input(key="student_id").input("").run()
    at.button(key="make_plan").click().run()
    assert "plan" not in at.session_state


def test_drives_show_pay_description_and_criteria(env):
    at = _app()
    text = " ".join(m.value for m in at.markdown)
    metrics = {m.label: m.value for m in at.metric}
    assert "Base pay" in metrics and "CTC" in metrics
    assert "Job description" in text and "Selection criteria" in text
    assert "Sample Corp" in text and "CloudNine Systems" in text


def test_student_id_must_be_1_to_1000(env):
    at = _app()
    for bad in ("abc", "0", "1001", "STU-101"):
        at.text_input(key="student_id").input(bad).run()
        assert any("1 to 1000" in e.value for e in at.error)
    at.text_input(key="student_id").input("1000").run()
    assert not any("1 to 1000" in e.value for e in at.error)
