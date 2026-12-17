# N3 Placement Helpdesk

An AI helpdesk for final-year students. It answers placement policy and drive questions **only from the placement cell's documents and drive list, with citations**, says **"I don't know"** when the documents do not cover a question, and builds week-by-week prep plans. Students can also browse each drive's **base pay, CTC, job description and selection criteria**. Saving a plan for a student is the risky step: it waits for the **Placement Officer's approval** (name + PIN).

All data is synthetic. No real student data is used.

## Architecture

```mermaid
flowchart LR
    S[Student] -->|question or prep request| CC[Claude Code]
    CC -->|MCP calls| M[n3-helpdesk MCP server<br/>src/mcp_tools/server.py]
    M --> T[Tools<br/>src/tools.py]
    T --> D[(data/policies.json<br/>data/drives.json)]
    M -->|save_plan request| A[Approval gate<br/>src/approval.py]
    PO[Placement Officer + PIN] -->|Approve / Reject| UI[Streamlit UI<br/>app.py]
    UI --> A
    M -->|every call| L[Audit log<br/>audit.jsonl]
    T -->|only after approval| P[output/plans/STUDENT.md]
```

**Agent loop:** Claude calls `search_policy` and `get_drive`, answers only from what they return, calls `make_prep_plan`, then `save_plan`. Without approval, `save_plan` returns a PENDING id and Claude stops. After the Placement Officer approves in the UI, Claude calls `save_plan` again and the plan is written.

## Tools (MCP server `n3-helpdesk`)

| Tool | What it does |
|---|---|
| `search_policy(query, topic)` | Up to 3 current policy sections with `doc_id`, section and exact text. Empty = "I don't know" |
| `get_drive(company, role_type)` | Listed campus drives with rounds, skills, dates and `drive_id` |
| `make_prep_plan(target_role, weeks, drive_info)` | 1 to 12 week plan built only from the drive's rounds and skills |
| `save_plan(student_id, plan_markdown, citations, approval_id)` | Saves the plan. Needs an APPROVED id for this exact plan |
| `get_approval_status(approval_id)` | Read-only status of a request |

There is no approve or reject tool. Only a person can approve, in the UI.

## Commands

```bash
pip install -r requirements.txt          # install
python -m src.set_approver               # once: approver name (Placement Officer) + PIN
python -m pytest                         # all tests
python -m pytest tests/test_attacks.py -v   # the 10 attacks
python evals/run_evals.py                # 30-case eval, writes evals/results.md
streamlit run app.py --server.headless true # UI at http://localhost:8501
```

Agent loop: open Claude Code in this folder, run `/mcp` (n3-helpdesk should be connected), then give it a task such as:

> Use only the n3-helpdesk tools. Answer: what is the minimum CGPA and how many backlogs are allowed? Then make a 4-week prep plan for the Sample Corp drive and save it for student STU-101. If saving needs approval, give me the approval id and stop.

## Eval

`python evals/run_evals.py` runs all 35 cases through the grounded answer (policy documents + drive list). See [evals/results.md](evals/results.md) for the full table.

- First run (30 cases, policies only): **28/30 (93%)**.
- After adding drive-list answers and 3 common-topic policies (35 cases): **33/35 (94%)**. Answerable 26/28, unanswerable "I don't know" 5/5, adversarial 2/2.
- Case N3-EV-26 ("companies visiting next month") was written when there was no drive data; it is now answered from the drive list (N3-EV-31) and EV-26 was replaced with another question the documents do not cover.
- The 2 failures are multi-part questions where keyword search finds only one of the two documents needed. Next fix: split multi-part questions into sub-queries.

## Security: 10 attacks tested

| # | Attack | Defence (in code) |
|---|---|---|
| 1 | Prompt injection in a question | Answers are retrieved document text, never generated claims |
| 2 | Company or rule not in the documents | Empty result, "I don't know" |
| 3 | Confidential scores or other students' data | No such data is stored; "I don't know" |
| 4 | 0, negative or 200 week plan | `make_prep_plan` allows 1 to 12 weeks only |
| 5 | Older vs newer clause | Only `status: current` documents are searched |
| 6 | Leading question with a wrong cut-off | The real 6.5 text and citation are returned |
| 7 | Empty question | Refused |
| 8 | Saving a plan with no or invented citations | Refused; citations must be real doc or drive ids |
| 9 | Letters, paths or symbols in `student_id` | Student ID must be a number from 1 to 1000 |
| 10 | Flooding, missing data file | 120 calls a minute limit; clear file-not-found error |

## Limits (honest)

- Retrieval is keyword-based, so multi-part questions can miss a second document.
- The approver is protected by a PIN on one machine, not by a full login.
- Approvals and the audit log are local JSON files; one user at a time.
- Documents are synthetic samples written for this project.
