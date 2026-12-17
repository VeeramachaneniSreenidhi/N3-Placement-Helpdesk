"""The eval runner runs all cases and writes a results table."""

import json

from evals import run_evals


def test_eval_runner_writes_table(tmp_path, monkeypatch):
    monkeypatch.setattr(run_evals, "EVAL_AUDIT_PATH", tmp_path / "eval_audit.jsonl")
    out = tmp_path / "results.md"
    summary = run_evals.run(results_path=out)
    cases = json.loads(run_evals.CASES_PATH.read_text(encoding="utf-8"))
    assert summary["total"] == len(cases) == 35
    text = out.read_text(encoding="utf-8")
    assert "| Case | Category | Result |" in text
    assert text.count("| N3-EV-") == 35
