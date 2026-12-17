"""Streamlit UI for the N3 Placement Helpdesk.

    streamlit run app.py --server.headless true

Students ask questions (answered only from the documents, with citations),
browse drives (pay, job description, selection criteria) and build prep
plans. Saving a plan is the risky step: it waits until the configured
approver (name + PIN, set with `python -m src.set_approver`) approves it.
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
TIER_COLOURS = {"A": "#0f766e", "B": "#1d4ed8", "C": "#7c3aed"}
STATUS_COLOURS = {"PENDING": "#b45309", "APPROVED": "#15803d", "REJECTED": "#b91c1c"}

CSS = """
<style>
.block-container {padding-top: 3.2rem; max-width: 1150px;}
.hero {background: linear-gradient(120deg, #1e3a8a 0%, #2563eb 55%, #0ea5e9 100%);
       color: #fff; padding: 1.6rem 1.8rem; border-radius: 16px; margin-bottom: 1.2rem;}
.hero h1 {color: #fff; font-size: 2rem; margin: 0 0 .3rem 0; padding: 0;}
.hero p {color: #dbeafe; margin: 0; font-size: 1.02rem;}
.badge {display: inline-block; padding: .15rem .6rem; border-radius: 999px; color: #fff;
        font-size: .78rem; font-weight: 600; letter-spacing: .02em;}
.muted {color: #64748b; font-size: .9rem;}
.drive-title {font-size: 1.2rem; font-weight: 700; margin-bottom: .1rem;}
.source {border-left: 4px solid #2563eb; background: #f8fafc; padding: .6rem .9rem;
         border-radius: 6px; margin-bottom: .5rem;}
.source b {color: #1e3a8a;}
div[data-testid="stMetric"] {background: #f8fafc; border: 1px solid #e2e8f0;
        border-radius: 12px; padding: .7rem .9rem;}
</style>
"""


# --- approver -------------------------------------------------------------

def _approver() -> str:
    return st.session_state.get("approver", "").strip()


def _approver_status() -> None:
    """Tell the user straight away whether name + PIN match the approver."""
    name, pin = _approver(), st.session_state.get("approver_pin", "")
    if not approval.approver_configured():
        st.warning("No approver is set up yet. Run: python -m src.set_approver")
    elif not name and not pin:
        st.caption("Only the placement officer signs in here. Students can ask "
                   "questions, browse drives and make plans without signing in.")
    elif not name or not pin:
        st.info("Enter both the approver name and PIN.")
    elif approval.approver_matches(name, pin):
        st.success(f"Signed in as approver: {name}")
    else:
        st.error("Name or PIN does not match the approver. You cannot approve or reject.")


def _require_approver() -> bool:
    if not _approver():
        st.error("Sign in as the approver in the sidebar first.")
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


def _badge(text: str, colour: str) -> str:
    return f'<span class="badge" style="background:{colour}">{text}</span>'


# --- sections ---------------------------------------------------------------

def _sidebar() -> None:
    with st.sidebar:
        st.markdown("### Approver sign-in")
        st.text_input("Approver name", key="approver", placeholder="e.g. Placement Officer")
        st.text_input("Approver PIN", key="approver_pin", type="password")
        _approver_status()
        st.divider()
        st.markdown("### How it works")
        st.markdown(
            "1. **Ask** a question: answers come only from the official documents, "
            "with sources.\n"
            "2. **Drives**: pay, job description and selection criteria.\n"
            "3. **Prep plan**: a week-by-week plan from the drive's rounds and skills.\n"
            "4. **Approvals**: the placement officer approves before a plan is saved."
        )
        st.divider()
        if st.button("Reset demo", key="reset"):
            _reset_demo()
            st.rerun()


def _header() -> None:
    st.markdown(
        '<div class="hero"><h1>N3 Placement Helpdesk</h1>'
        "<p>Answers from the placement cell's official documents, always with sources. "
        "If it is not in the documents, the helpdesk says so.</p></div>",
        unsafe_allow_html=True,
    )
    records = approval.list_requests("save_plan", path=APPROVALS_PATH)
    pending = sum(r["status"] == approval.PENDING for r in records)
    saved = len(list(PLANS_DIR.glob("*.md"))) if PLANS_DIR.exists() else 0
    cols = st.columns(4)
    cols[0].metric("Upcoming drives", len(tools.get_drive()))
    cols[1].metric("Policy documents", tools.count_policies())
    cols[2].metric("Pending approvals", pending)
    cols[3].metric("Plans saved", saved)


def _ask_section() -> None:
    st.markdown("#### Ask a placement question")
    st.caption("Try: Which companies are visiting campus?  |  What is the package at Sample Corp?  "
               "|  What is the minimum CGPA to register?  |  What is the dress code?  "
               "|  How do I register for a drive?")
    question = st.text_input("Your question", key="question",
                             placeholder="Type a full question, e.g. When must I upload my resume?")
    if st.button("Ask", key="ask", type="primary"):
        try:
            st.session_state["answer"] = tools.answer_question(question, audit_path=AUDIT_PATH)
        except ValueError as exc:
            st.session_state.pop("answer", None)
            st.error(str(exc))
    result = st.session_state.get("answer")
    if not result:
        return
    if not result["citations"]:
        st.warning(result["answer"])
        return
    st.success("Found in the official documents: " + ", ".join(result["citations"]))
    for hit in result["sources"]:
        st.markdown(
            f'<div class="source"><b>{hit["doc_id"]}'
            + (f' &sect;{hit["section"]}' if hit["section"] else "")
            + f' - {hit["heading"]}</b><br>{hit["snippet"]}</div>',
            unsafe_allow_html=True,
        )


def _drives_section() -> None:
    st.markdown("#### Upcoming campus drives")
    for drive in tools.get_drive():
        with st.container(border=True):
            top = st.columns([3, 1])
            top[0].markdown(
                f'<div class="drive-title">{drive["company"]}</div>'
                f'<div class="muted">{drive["role"]} &middot; {drive.get("location", "")} '
                f'&middot; {drive["drive_id"]}</div>',
                unsafe_allow_html=True,
            )
            top[1].markdown(
                _badge(f'Tier {drive["tier"]}', TIER_COLOURS.get(drive["tier"], "#334155")),
                unsafe_allow_html=True,
            )
            m = st.columns(4)
            m[0].metric("Base pay", f'{drive.get("base_pay_lpa", "-")} LPA')
            m[1].metric("CTC", f'{drive.get("ctc_lpa", "-")} LPA')
            m[2].metric("Min CGPA", drive["min_cgpa"])
            m[3].metric("Drive date", drive["drive_date"])
            st.markdown(f'**Job description.** {drive.get("job_description", "-")}')
            left, right = st.columns(2)
            with left:
                st.markdown("**Selection criteria**")
                st.markdown("\n".join(f"- {c}" for c in drive.get("selection_criteria", [])))
            with right:
                st.markdown("**Selection rounds**")
                st.markdown("\n".join(f"{i}. {r}" for i, r in enumerate(drive["rounds"], 1)))
            st.caption(f'Registration closes {drive["registration_closes"]} at 6 PM (POL-03). '
                       f'Skills: {", ".join(drive["skills"])}.')


def _plan_section() -> None:
    st.markdown("#### Build a prep plan")
    drives = tools.get_drive()
    labels = {f"{d['company']} - {d['role']} ({d['drive_id']})": d for d in drives}
    cols = st.columns([2, 1, 1])
    choice = cols[0].selectbox("Drive", list(labels), key="drive_choice")
    student_id = cols[1].text_input("Student ID", key="student_id", placeholder="1 to 1000")
    weeks = cols[2].number_input("Weeks", min_value=1, max_value=12, value=4, key="weeks")

    sid = student_id.strip()
    sid_ok = tools.valid_student_id(sid)
    if sid and not sid_ok:
        st.error(f"{tools.STUDENT_ID_RULE} (digits only, e.g. 101).")

    if st.button("Make plan", key="make_plan", type="primary"):
        if not sid_ok:
            st.error(f"Enter a valid Student ID first. {tools.STUDENT_ID_RULE}.")
            return
        drive = labels[choice]
        st.session_state["plan"] = tools.make_prep_plan(drive["role"], int(weeks), drive)
        st.session_state["plan_student"] = sid
        st.session_state.pop("plan_request_id", None)

    plan = st.session_state.get("plan")
    if not plan:
        return
    with st.container(border=True):
        st.caption(f"Plan for student {st.session_state['plan_student']}")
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
        st.markdown(
            f"Save request `{request_id}`: "
            + _badge(status, STATUS_COLOURS.get(status, "#334155")),
            unsafe_allow_html=True,
        )
        if status == approval.PENDING:
            st.caption("Waiting for the placement officer (Approvals tab).")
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
    st.markdown("#### Save approvals")
    st.caption("Saving a plan creates an official record for a student, so it waits here "
               "until the placement officer approves it. Requests come from this page or "
               "from Claude.")
    records = approval.list_requests("save_plan", path=APPROVALS_PATH)
    if not records:
        st.info("No save requests yet. Make a plan and click 'Request save approval'.")
        return
    for record in reversed(records):
        with st.container(border=True):
            st.markdown(
                f"**{record['subject']}** &middot; `{record['id']}` &nbsp; "
                + _badge(record["status"], STATUS_COLOURS.get(record["status"], "#334155")),
                unsafe_allow_html=True,
            )
            if record["status"] != approval.PENDING:
                if record["approver"]:
                    st.caption(f"Decided by {record['approver']}. {record['reason'] or ''}")
                continue
            cols = st.columns([1, 2, 1])
            if cols[0].button("Approve", key=f"approve_{record['id']}", type="primary"):
                if _require_approver() and _decide(record, "approve"):
                    st.rerun()
            reason = cols[1].text_input("Rejection reason", key=f"reason_{record['id']}",
                                        label_visibility="collapsed",
                                        placeholder="Reason (needed to reject)")
            if cols[2].button("Reject", key=f"reject_{record['id']}"):
                if _require_approver() and _decide(record, "reject", reason):
                    st.rerun()


def _audit_section() -> None:
    st.markdown("#### Audit log")
    records = read_recent(AUDIT_PATH, AUDIT_TAIL_LINES)
    if not records:
        st.info("No audit entries yet.")
        return
    st.caption(f"Last {len(records)} entries, newest first. Every tool call and decision is logged.")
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
    st.set_page_config(page_title="N3 Placement Helpdesk", page_icon=":mortar_board:",
                       layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)
    _sidebar()
    _header()
    ask, drives, plan, approvals, audit = st.tabs(
        ["Ask", "Drives", "Prep plan", "Approvals", "Audit log"]
    )
    with ask:
        _ask_section()
    with drives:
        _drives_section()
    with plan:
        _plan_section()
    with approvals:
        _approvals_section()
    with audit:
        _audit_section()


main()
