"""Pure tool logic for the N3 Placement Helpdesk.

The four tools from spec.md plus answer_question, the grounded answer used by
the UI and the eval runner. No MCP wiring here, so tests and evals can import
these functions directly.

Grounding rule: every answer is built only from retrieved document text. If
nothing in the current documents matches well enough, the answer is
"I don't know".
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from src import approval
from src.approval import ApprovalError, plan_hash
from src.audit import DEFAULT_AUDIT_PATH, log_event

ROOT = Path(__file__).resolve().parent.parent
POLICIES_PATH = ROOT / "data" / "policies.json"
DRIVES_PATH = ROOT / "data" / "drives.json"
PLANS_DIR = ROOT / "output" / "plans"

IDK = "I don't know. This is not in the provided placement documents."
MAX_QUERY_CHARS = 500
MIN_WEEKS, MAX_WEEKS = 1, 12
MAX_PLAN_CHARS = 20_000
MAX_SECTIONS = 3
# A section must share at least this many distinct content words with the
# question, and cover this share of the question's content words.
MIN_MATCHED_TERMS = 2
MIN_COVERAGE = 0.25
STUDENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,32}$")

STOPWORDS = {
    "a", "about", "after", "again", "all", "am", "an", "and", "any", "are", "as",
    "at", "be", "before", "by", "can", "could", "do", "does", "for", "from",
    "had", "has", "have", "how", "i", "if", "in", "into", "is", "it", "its",
    "just", "long", "many", "me", "much", "must", "my", "need", "of", "on",
    "or", "our", "please", "should", "so", "still", "that", "the", "their",
    "them", "then", "there", "they", "this", "to", "up", "was", "we", "what",
    "when", "where", "which", "who", "why", "will", "with", "would", "you",
    "your", "anyway", "only", "stated", "day", "time", "student", "students",
    "placement", "cell", "college", "campus", "tell", "say", "says", "right",
}
SYNONYMS = {
    "withdraw": "withdrawal", "withdrew": "withdrawal", "registered": "register",
    "registration": "register", "late": "late", "cutoff": "cut-off",
    "pdf": "pdf", "id": "id", "enter": "enter", "carry": "carry",
    "contest": "contest", "suspended": "suspension", "suspend": "suspension",
    "reject": "reject", "rejected": "reject", "accepted": "accept",
    "accepting": "accept", "offers": "offer", "drives": "drive",
}


# --- helpers ----------------------------------------------------------------

def _terms(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9][a-z0-9.-]*", text.lower())
    out = set()
    for word in words:
        word = word.strip(".-")
        if not word or word in STOPWORDS:
            continue
        word = SYNONYMS.get(word, word)
        if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        out.add(word)
    return out


def _load_json(path: Path, label: str) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(f"{label} file not found: {path.name}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{label} file is not valid JSON: {exc}") from exc
    if not isinstance(data, list):
        raise ValueError(f"{label} file must be a JSON array")
    return data


def _clean_query(query: str) -> str:
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query must be a non-empty question")
    return query.strip()[:MAX_QUERY_CHARS]


# --- tool 1: search_policy --------------------------------------------------

def search_policy(
    query: str,
    topic: str | None = None,
    policies_path: Path | str = POLICIES_PATH,
) -> list[dict[str, Any]]:
    """Return up to 3 current policy sections that match the question.

    Each result has doc_id, title, section, heading and the exact snippet.
    Superseded documents are never returned. An empty list means the
    documents do not answer the question.
    """
    query = _clean_query(query)
    q_terms = _terms(query + " " + (topic or ""))
    if not q_terms:
        return []

    scored = []
    for doc in _load_json(Path(policies_path), "policies"):
        if doc.get("status") != "current":
            continue
        for sec in doc["sections"]:
            sec_terms = _terms(f"{doc['title']} {sec['heading']} {sec['text']}")
            matched = q_terms & sec_terms
            coverage = len(matched) / len(q_terms)
            if len(matched) >= MIN_MATCHED_TERMS and coverage >= MIN_COVERAGE:
                scored.append((len(matched), coverage, doc, sec))

    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return [
        {
            "doc_id": doc["doc_id"],
            "title": doc["title"],
            "section": sec["section"],
            "heading": sec["heading"],
            "snippet": sec["text"],
        }
        for _, _, doc, sec in scored[:MAX_SECTIONS]
    ]


# --- tool 2: get_drive ------------------------------------------------------

def get_drive(
    company: str | None = None,
    role_type: str | None = None,
    drives_path: Path | str = DRIVES_PATH,
) -> list[dict[str, Any]]:
    """Return drives matching company and/or role_type (case-insensitive).

    With no filters, every listed drive is returned. Each drive carries its
    drive_id as the source to cite.
    """
    drives = _load_json(Path(drives_path), "drives")
    result = []
    for drive in drives:
        if company and company.strip().lower() not in drive["company"].lower():
            continue
        if role_type and role_type.strip().lower() not in (
            drive["role_type"].lower() + " " + drive["role"].lower()
        ):
            continue
        result.append(drive)
    return result


# --- tool 3: make_prep_plan -------------------------------------------------

def make_prep_plan(target_role: str, weeks: int, drive_info: dict[str, Any]) -> dict[str, Any]:
    """Build a week-by-week prep plan from a drive's listed rounds and skills.

    Nothing is invented: every week uses only the drive's own rounds and
    skills, and the drive_id is returned as the citation.
    """
    if not target_role or not str(target_role).strip():
        raise ValueError("target_role must be non-empty")
    if not isinstance(weeks, int) or isinstance(weeks, bool):
        raise ValueError("weeks must be a whole number")
    if not MIN_WEEKS <= weeks <= MAX_WEEKS:
        raise ValueError(f"weeks must be between {MIN_WEEKS} and {MAX_WEEKS}")
    for key in ("drive_id", "company", "rounds", "skills"):
        if key not in drive_info:
            raise ValueError(f"drive_info is missing {key!r}; get it from get_drive first")
    rounds, skills = list(drive_info["rounds"]), list(drive_info["skills"])
    if not rounds or not skills:
        raise ValueError("drive_info must list rounds and skills")

    topics = [f"Skill: {s}" for s in skills] + [f"Practice round: {r}" for r in rounds]
    per_week = [topics[i::weeks] for i in range(weeks)]
    lines = [
        f"# Prep plan: {target_role} at {drive_info['company']}",
        "",
        f"Source: drive {drive_info['drive_id']} (rounds and skills as listed by the placement cell).",
        "",
    ]
    for number, items in enumerate(per_week, start=1):
        if not items:
            items = ["Revise all topics and take one full mock of every round"]
        lines.append(f"## Week {number}")
        lines += [f"- {item}" for item in items]
        lines.append("")
    return {"plan_markdown": "\n".join(lines), "citations": [drive_info["drive_id"]]}


# --- tool 4: save_plan (gated by approval) ---------------------------------

def _known_doc_ids(policies_path: Path | str, drives_path: Path | str) -> set[str]:
    ids = {d["doc_id"] for d in _load_json(Path(policies_path), "policies")
           if d.get("status") == "current"}
    ids |= {d["drive_id"] for d in _load_json(Path(drives_path), "drives")}
    return ids


def save_plan(
    student_id: str,
    plan_markdown: str,
    citations: list[str],
    approval_id: str | None = None,
    plans_dir: Path | str = PLANS_DIR,
    approvals_path: Path | str = approval.DEFAULT_APPROVALS_PATH,
    audit_path: Path | str = DEFAULT_AUDIT_PATH,
    policies_path: Path | str = POLICIES_PATH,
    drives_path: Path | str = DRIVES_PATH,
) -> dict[str, Any]:
    """Save a student's plan as Markdown. Needs an APPROVED approval id.

    Without approval_id, a PENDING save_plan request is created and
    ApprovalError is raised with its id. The approval is bound to a hash of
    the student id, plan and citations, so any change needs a new approval.
    """
    if not isinstance(student_id, str) or not STUDENT_ID_PATTERN.match(student_id):
        raise ValueError("student_id may only use letters, digits, - and _ (max 32)")
    if not plan_markdown or not plan_markdown.strip():
        raise ValueError("plan_markdown must be non-empty")
    if len(plan_markdown) > MAX_PLAN_CHARS:
        raise ValueError(f"plan_markdown is longer than {MAX_PLAN_CHARS} characters")
    if not citations:
        raise ValueError("citations must not be empty: every plan must cite its sources")
    unknown = sorted(set(citations) - _known_doc_ids(policies_path, drives_path))
    if unknown:
        raise ValueError(f"unknown citations (not in the documents): {unknown}")

    subject = f"plan for {student_id}"
    digest = plan_hash(
        [{"student_id": student_id, "plan": plan_markdown, "citations": sorted(citations)}],
        subject,
    )
    if approval_id is None:
        record = approval.request(
            "save_plan", subject, plan_digest=digest,
            path=approvals_path, audit_path=audit_path,
        )
        raise ApprovalError(f"saving {subject} is PENDING approval", record["id"])

    approval.require_approved(
        approval_id, "save_plan", subject, plan_digest=digest,
        path=approvals_path, audit_path=audit_path,
    )
    target = Path(plans_dir) / f"{student_id}.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    body = plan_markdown.rstrip() + "\n\nSources: " + ", ".join(sorted(citations)) + "\n"
    target.write_text(body, encoding="utf-8")
    return {"saved": True, "path": str(target), "confirmation_id": approval_id}


# --- grounded answer (UI + evals) -------------------------------------------

def answer_question(
    query: str,
    policies_path: Path | str = POLICIES_PATH,
    audit_path: Path | str = DEFAULT_AUDIT_PATH,
) -> dict[str, Any]:
    """Answer only from retrieved policy text, with citations, or say IDK.

    The answer is the retrieved snippets themselves, so it can never state
    a cutoff, date or figure that is not in the documents.
    """
    hits = search_policy(query, policies_path=policies_path)
    if not hits:
        log_event("answer", "answer_question", {"query": query},
                  {"fallback": "I don't know"}, "idk", "not_required", path=audit_path)
        return {"answer": IDK, "citations": [], "sources": []}

    lines = [f"{h['snippet']} [{h['doc_id']} §{h['section']}]" for h in hits]
    citations = sorted({h["doc_id"] for h in hits})
    log_event("answer", "answer_question", {"query": query},
              {"citations": citations}, "answered", "not_required", path=audit_path)
    return {"answer": "\n".join(lines), "citations": citations, "sources": hits}
