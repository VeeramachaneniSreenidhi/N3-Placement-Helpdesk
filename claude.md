# CLAUDE.md — N3: Placement Helpdesk

## Context
Read `spec.md` first. This repository implements the **Placement Helpdesk** agent and MCP tools that answer student policy and drive questions strictly from provided documents with citations, say `"I don't know"` when information is absent, and build/save grounded prep plans.

## Folder Structure
- `spec.md` — Product, tool, guardrail, eval, attack, and demo specification.
- `CLAUDE.md` — Repository conventions and instructions for Claude Code.
- `data/policies.json` — Sample placement policy documents.
- `data/drives.json` — Sample company drive records.
- `src/tools.py` — Pure tool logic (`search_policy`, `get_drive`, `make_prep_plan`, `save_plan`, `answer_question`).
- `src/mcp_tools/server.py` — MCP server `n3-helpdesk` that exposes the tools to Claude (no approve tool).
- `src/approval.py`, `src/audit.py` — Approval gate (Placement Officer + PIN) and audit log.
- `app.py` — Streamlit UI.
- `evals/` — 30-case evaluation dataset, `run_evals.py` runner and `results.md` table.
- `audit.jsonl` — Append-only audit log (gitignored).

## Coding & Agent Rules
- Keep tool functions deterministic and easy to test directly in Python before exposing via MCP.
- Enforce strict grounding: if a fact is not supported by the loaded policy/drive data, return `"I don't know"` rather than guessing.
- Validate inputs (e.g., `weeks` between 1 and 12, non-empty query) and write structured entries to `audit.jsonl`.
- Do not commit `.env` or personal/student PII.
