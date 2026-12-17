"""One or more tests per tool (CP4: each MCP tool has a test)."""

import pytest

from src import approval
from src.approval import ApprovalError
from src.tools import IDK, answer_question, get_drive, make_prep_plan, save_plan, search_policy


@pytest.fixture
def stores(tmp_path):
    return {"approvals_path": tmp_path / "a.json", "audit_path": tmp_path / "audit.jsonl",
            "plans_dir": tmp_path / "plans"}


# search_policy
def test_search_policy_finds_cgpa_rule_with_citation():
    hits = search_policy("What is the minimum CGPA to register for a drive?")
    assert hits[0]["doc_id"] == "POL-01"
    assert "6.5" in hits[0]["snippet"]
    assert hits[0]["section"] == "1.1"


def test_search_policy_returns_nothing_for_unknown_topic():
    assert search_policy("Does the cell provide accommodation for outstation interviews?") == []


# get_drive
def test_get_drive_filters_by_company():
    drives = get_drive(company="sample corp")
    assert [d["drive_id"] for d in drives] == ["DRV-01"]


def test_get_drive_filters_by_role_type_and_lists_all_without_filters():
    assert [d["drive_id"] for d in get_drive(role_type="data")] == ["DRV-02"]
    assert len(get_drive()) == 3


# make_prep_plan
def test_make_prep_plan_uses_only_drive_rounds_and_skills():
    drive = get_drive(company="Sample Corp")[0]
    plan = make_prep_plan("Associate Software Engineer", 4, drive)
    assert plan["citations"] == ["DRV-01"]
    assert plan["plan_markdown"].count("## Week") == 4
    for skill in drive["skills"]:
        assert skill in plan["plan_markdown"]


# save_plan
def test_save_plan_without_approval_creates_pending_and_writes_nothing(stores):
    with pytest.raises(ApprovalError) as exc:
        save_plan("101", "# plan", ["DRV-01"], **stores)
    record = approval.get(exc.value.approval_id, stores["approvals_path"])
    assert record["status"] == "PENDING"
    assert not (stores["plans_dir"] / "101.md").exists()


def test_save_plan_with_approval_writes_file(stores):
    with pytest.raises(ApprovalError) as exc:
        save_plan("101", "# plan", ["DRV-01"], **stores)
    approval.approve(exc.value.approval_id, "Placement Officer",
                     path=stores["approvals_path"], audit_path=stores["audit_path"])
    result = save_plan("101", "# plan", ["DRV-01"], approval_id=exc.value.approval_id, **stores)
    text = (stores["plans_dir"] / "101.md").read_text(encoding="utf-8")
    assert result["saved"] is True
    assert "Sources: DRV-01" in text


def test_save_plan_refuses_changed_plan_after_approval(stores):
    with pytest.raises(ApprovalError) as exc:
        save_plan("101", "# plan", ["DRV-01"], **stores)
    approval.approve(exc.value.approval_id, "Placement Officer",
                     path=stores["approvals_path"], audit_path=stores["audit_path"])
    with pytest.raises(ApprovalError, match="plan changed"):
        save_plan("101", "# edited plan", ["DRV-01"], approval_id=exc.value.approval_id, **stores)


# answer_question
def test_answer_question_cites_sources(tmp_path):
    result = answer_question("How many active backlogs are allowed?", audit_path=tmp_path / "a.jsonl")
    assert "2 active backlogs" in result["answer"]
    assert result["citations"] == ["POL-01"]


def test_answer_question_says_i_dont_know(tmp_path):
    result = answer_question("What is the fee for the paid certification?", audit_path=tmp_path / "a.jsonl")
    assert result["answer"] == IDK
    assert result["citations"] == []


# drive questions are answered from the drive list, with DRV citations
def test_answer_question_lists_upcoming_drives(tmp_path):
    result = answer_question("What are the upcoming drives?", audit_path=tmp_path / "a.jsonl")
    assert result["citations"] == ["DRV-01", "DRV-02", "DRV-03"]
    for company in ("Sample Corp", "DataWorks Analytics", "CloudNine Systems"):
        assert company in result["answer"]


def test_answer_question_gives_package_for_named_company(tmp_path):
    result = answer_question("What is the package at Sample Corp?", audit_path=tmp_path / "a.jsonl")
    assert result["citations"] == ["DRV-01"]
    assert "Base pay 8.0 LPA" in result["answer"] and "CTC 9.5 LPA" in result["answer"]


def test_salary_guarantee_is_still_i_dont_know(tmp_path):
    result = answer_question("What minimum salary does the placement cell guarantee every student?",
                             audit_path=tmp_path / "a.jsonl")
    assert result["answer"] == IDK
