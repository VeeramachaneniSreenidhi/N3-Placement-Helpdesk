"""Streamlit UI for the N3 Placement Helpdesk.

    streamlit run app.py --server.headless true

Students ask questions (answered only from the documents, with citations)
and build prep plans. Saving a plan is the risky step: it waits until the
configured approver (name + PIN) approves it here.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import streamlit as st

from src import approval, tools
from src.approval import ApprovalError
from src.audit import DEFAULT_AUDIT_PATH, read_recent, table_row

ROOT = Path(__file__).resolve().parent
APPROVALS_PATH = Path(os.environ.get("HELPDESK_APPROVALS", approval.DEFAULT_APPROVALS_PATH))
AUDIT_PATH = Path(os.environ.get("HELPDESK_AUDIT", DEFAULT_AUDIT_PATH))
PLANS_DIR = Path(os.environ.get("HELPDESK_PLANS", tools.PLANS_DIR))
AUDIT_TAIL_LINES = 20


def _approver() -> str:
    return st.session_state.get("approver", "").strip()


def _require_approver() -> bool:
    if not _approver():
        st.error("Enter the approver name at the top of the page first.")
        return False
    try:
        approval.verify_approver(
            _approver(), st.session_state.get("approver_pin", ""), audit_path=AUDIT_PATH
        )
    except ApprovalError as exc:
        st.error(f"Not allowed: {exc}")
        return False
    return True


def _decide(record: dict, action: str, reason: str = "") -> bool:
    try:
        if action == "approve":
            approval.approve(record["id"], _approver(), path=APPROVALS_PATH, audit_path=AUDIT_PATH)
        else:
            approval.reject(record["id"], _approver(), reason, path=APPROVALS_PATH,
                            audit_path=AUDIT_PATH)
    except (ApprovalError, ValueError) as exc:
        st.error(str(exc))
        return False
    return True


def _ask_section() -> None:
    st.subheader("Ask the helpdesk")
    question = st.text_input("Your question", key="question",
                             placeholder="e.g. What is the minimum CGPA to register?")
    if st.button("Ask", key="ask"):
        try:
            st.session_state["answer"] = tools.answer_question(question, audit_path=AUDIT_PATH)
        except ValueError as exc:
            st.session_state.pop("answer", None)
            st.error(str(exc))
    result = st.session_state.get("answer")
    if result:
        if result["citations"]:
            st.success(result["answer"])
            st.caption("Sources: " + ", ".join(result["citations"]))
        else:
            st.warning(result["answer"])


def _plan_section() -> None:
    st.subheader("Prep plan")
    drives = tools.get_drive()
    st.dataframe(
        [{"drive": d["drive_id"], "company": d["company"], "role": d["role"],
          "tier": d["tier"], "min CGPA": d["min_cgpa"], "drive date": d["drive_date"]}
         for d in drives],
        hide_index=True,
    )
    labels = {f"{d['company']} - {d['role']} ({d['drive_id']})": d for d in drives}
    choice = st.selectbox("Drive", list(labels), key="drive_choice")
    student_id = st.text_input("Student ID", key="student_id", placeholder="e.g. STU-101")
    weeks = st.number_input("Weeks", min_value=1, max_value=12, value=4, key="weeks")

    if st.button("Make plan", key="make_plan"):
        drive = labels[choice]
        st.session_state["plan"] = tools.make_prep_plan(drive["role"], int(weeks), drive)
        st.session_state["plan_student"] = student_id.strip()
        st.session_state.pop("plan_request_id", None)

    plan = st.session_state.get("plan")
    if not plan:
        return
    st.markdown(plan["plan_markdown"])

    if st.button("Request save approval", key="request_save"):
        try:
            tools.save_plan(st.session_state["plan_student"], plan["plan_markdown"],
                            plan["citations"], plans_dir=PLANS_DIR,
                            approvals_path=APPROVALS_PATH, audit_path=AUDIT_PATH)
        except ApprovalError as exc:
            st.session_state["plan_request_id"] = exc.approval_id
        except ValueError as exc:
            st.error(str(exc))

    request_id = st.session_state.get("plan_request_id")
    if request_id:
        status = approval.get(request_id, APPROVALS_PATH)["status"]
        st.info(f"Save request {request_id}: {status}")
        if st.button("Save plan", key="save_plan", disabled=status != approval.APPROVED):
            try:
                saved = tools.save_plan(
                    st.session_state["plan_student"], plan["plan_markdown"], plan["citations"],
                    approval_id=request_id, plans_dir=PLANS_DIR,
                    approvals_path=APPROVALS_PATH, audit_path=AUDIT_PATH,
                )
                st.success(f"Saved to {saved['path']}")
            except (ApprovalError, ValueError) as exc:
                st.error(f"Not saved: {exc}")


def _approvals_section() -> None:
    st.subheader("Save approvals (from the UI or from Claude)")
    records = approval.list_requests("save_plan", path=APPROVALS_PATH)
    if not records:
        st.info("No save requests yet.")
        return
    for record in records:
        with st.container(border=True):
            st.markdown(f"**{record['subject']}** - id `{record['id']}` - status: `{record['status']}`")
            if record["status"] != approval.PENDING:
                if record["approver"]:
                    st.caption(f"Decided by {record['approver']}. {record['reason'] or ''}")
                continue
            cols = st.columns([1, 2, 1])
            if cols[0].button("Approve", key=f"approve_{record['id']}"):
                if _require_approver() and _decide(record, "approve"):
                    st.rerun()
            reason = cols[1].text_input("Rejection reason", key=f"reason_{record['id']}")
            if cols[2].button("Reject", key=f"reject_{record['id']}"):
                if _require_approver() and _decide(record, "reject", reason):
                    st.rerun()


def _audit_section() -> None:
    st.subheader("Audit log")
    records = read_recent(AUDIT_PATH, AUDIT_TAIL_LINES)
    if not records:
        st.info("No audit entries yet.")
        return
    st.caption(f"Last {len(records)} entries, newest first.")
    st.dataframe([table_row(r) for r in records], hide_index=True)
    with st.expander("Raw JSON"):
        st.code("\n".join(json.dumps(r, ensure_ascii=False) for r in records), language="json")


def _reset_demo() -> None:
    for path in (APPROVALS_PATH, AUDIT_PATH):
        if path.exists():
            path.unlink()
    for key in ("answer", "plan", "plan_student", "plan_request_id"):
        st.session_state.pop(key, None)


def main() -> None:
    st.set_page_config(page_title="N3 Placement Helpdesk", layout="wide")
    st.title("N3 Placement Helpdesk")
    st.text_input("Approver name", key="approver", placeholder="e.g. Placement Officer")
    st.text_input("Approver PIN", key="approver_pin", type="password")

    _ask_section()
    _plan_section()
    _approvals_section()
    _audit_section()

    st.divider()
    if st.button("Reset demo", key="reset"):
        _reset_demo()
        st.rerun()


main()
