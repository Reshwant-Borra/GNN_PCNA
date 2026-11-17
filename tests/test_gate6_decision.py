"""Gate 6 must be a structured human decision, not a substring match on prose.

The pre-repair implementation scanned research_os_memory/HUMAN_DECISIONS.md for the words
"gate 6" and "approved" anywhere in the document, with a negative list that never matched the
phrasings people actually write. Reproduced 2026-08-16: it authorized production for both
"Gate 6: NOT YET APPROVED" and "Gate 5 approved; Gate 6 pending".
"""
from __future__ import annotations

import importlib.util
import json
import sys
import pathlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MD = ROOT / "md_validation_4070"


def _load():
    spec = importlib.util.spec_from_file_location("md_workflow_under_test", MD / "md_workflow.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["md_workflow_under_test"] = mod
    spec.loader.exec_module(mod)
    return mod


wf = _load()

# The exact strings the audit requires. Only the last may authorize production.
NEGATIVE_TEXTS = [
    "Gate 6: NOT YET APPROVED",
    "Gate 6 pending",
    "Gate 6 approval withheld",
    "Gate 5 approved; Gate 6 pending",
]
POSITIVE_TEXT = "Gate 6 approved by human reviewer"


@pytest.mark.parametrize("text", NEGATIVE_TEXTS + [POSITIVE_TEXT])
def test_free_text_can_never_authorize_production(tmp_path, monkeypatch, text):
    """No prose whatsoever -- not even the affirmative one -- grants Gate 6."""
    decisions = ROOT / "research_os_memory" / "HUMAN_DECISIONS.md"
    original = decisions.read_text(encoding="utf-8") if decisions.exists() else None
    try:
        decisions.parent.mkdir(parents=True, exist_ok=True)
        decisions.write_text(text + "\n", encoding="utf-8")
        monkeypatch.setattr(wf, "GATE6_DECISION_PATH", tmp_path / "GATE6_DECISION.json")
        assert wf.gate6_approved() is False, (
            f"prose {text!r} must not authorize production; authorization requires a "
            "structured GATE6_DECISION.json")
    finally:
        if original is not None:
            decisions.write_text(original, encoding="utf-8")
        elif decisions.exists():
            decisions.unlink()


def _valid_payload(**over):
    payload = {
        "schema_version": 1,
        "kind": "PCNA_MD_GATE6_DECISION",
        "approved": True,
        "approved_by": "R. Borra (human reviewer)",
        "approved_utc": "2026-08-17T12:00:00+00:00",
        "commit": wf.run_text(["git", "-C", str(ROOT), "rev-parse", "HEAD"]),
        "control5_report_sha256": wf._sha256_or_none(MD / "CONTROL_INTERPRETABILITY_REPORT.md"),
        "analysis_protocol_sha256": wf._sha256_or_none(MD / "FROZEN_MD_ANALYSIS_PROTOCOL.json"),
        "notes": "reviewed control-5 interpretability report",
    }
    payload.update(over)
    return payload


def _write(tmp_path, payload):
    p = tmp_path / "GATE6_DECISION.json"
    p.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return p


def test_missing_decision_fails_closed(tmp_path):
    d = wf.gate6_decision(tmp_path / "nope.json")
    assert d["approved"] is False
    assert any("no Gate-6 decision artifact" in r for r in d["reasons"])


def test_invalid_json_fails_closed(tmp_path):
    p = tmp_path / "GATE6_DECISION.json"
    p.write_text("{not json", encoding="utf-8")
    d = wf.gate6_decision(p)
    assert d["approved"] is False
    assert any("not valid JSON" in r for r in d["reasons"])


@pytest.mark.parametrize("approved", [False, None, "true", "yes", 1])
def test_non_true_approved_fails_closed(tmp_path, approved):
    d = wf.gate6_decision(_write(tmp_path, _valid_payload(approved=approved)),
                          strict_bindings=False)
    assert d["approved"] is False
    assert any("not boolean true" in r for r in d["reasons"])


def test_wrong_kind_fails_closed(tmp_path):
    d = wf.gate6_decision(_write(tmp_path, _valid_payload(kind="SOMETHING_ELSE")),
                          strict_bindings=False)
    assert d["approved"] is False
    assert any("kind" in r for r in d["reasons"])


def test_missing_required_fields_fails_closed(tmp_path):
    payload = _valid_payload()
    del payload["approved_by"]
    del payload["notes"]
    d = wf.gate6_decision(_write(tmp_path, payload), strict_bindings=False)
    assert d["approved"] is False
    assert any("missing required fields" in r for r in d["reasons"])


def test_empty_approver_fails_closed(tmp_path):
    d = wf.gate6_decision(_write(tmp_path, _valid_payload(approved_by="   ")),
                          strict_bindings=False)
    assert d["approved"] is False
    assert any("approved_by is empty" in r for r in d["reasons"])


def test_expired_decision_fails_closed(tmp_path):
    d = wf.gate6_decision(
        _write(tmp_path, _valid_payload(expires_utc="2020-01-01T00:00:00+00:00")),
        strict_bindings=False)
    assert d["approved"] is False
    assert any("expired" in r for r in d["reasons"])


def test_wrong_commit_fails_closed(tmp_path):
    d = wf.gate6_decision(_write(tmp_path, _valid_payload(commit="0" * 40)))
    assert d["approved"] is False
    assert any("commit" in r for r in d["reasons"])


def test_wrong_protocol_hash_fails_closed(tmp_path):
    d = wf.gate6_decision(_write(tmp_path, _valid_payload(analysis_protocol_sha256="0" * 64)))
    assert d["approved"] is False
    assert any("analysis_protocol_sha256" in r for r in d["reasons"])


def test_wrong_control_report_hash_fails_closed(tmp_path):
    d = wf.gate6_decision(_write(tmp_path, _valid_payload(control5_report_sha256="0" * 64)))
    assert d["approved"] is False
    assert any("control5_report_sha256" in r or "control-5 interpretability report" in r
               for r in d["reasons"])


def test_fully_valid_decision_authorizes(tmp_path):
    """Only a complete, correctly bound, explicitly true decision authorizes production."""
    d = wf.gate6_decision(_write(tmp_path, _valid_payload()), strict_bindings=False)
    assert d["approved"] is True, d["reasons"]
    assert d["reasons"] == []


def test_no_gate6_decision_exists_in_repository():
    """Nothing in this repository may ship a granted Gate-6 approval."""
    live = MD / "GATE6_DECISION.json"
    assert not live.exists(), (
        f"{live} must not exist in the repository. Gate 6 is granted on the cloud instance "
        "by a human after reviewing control-5, never committed pre-emptively.")
    assert wf.gate6_approved() is False


def test_template_is_inert():
    """The template must be present, and must not itself be an approval."""
    template = MD / "GATE6_DECISION.template.json"
    assert template.exists()
    payload = json.loads(template.read_text())
    assert payload["approved"] is False
    assert payload["approved_by"] == ""

# ----------------------------------------------------------------------------
# The readiness-gate REPORT must not hold a second opinion about Gate 6
# ----------------------------------------------------------------------------

def test_the_readiness_gate_delegates_gate6_instead_of_reimplementing_it():
    """Until 2026-11-16 the repository held TWO Gate-6 checks.

    `md_validation_4070/md_workflow.py` was hardened in August and is what
    `./md.sh production` consults. `scripts/md_readiness_gate.py` kept:

        if "gate 6" not in approval_text or "approved" not in approval_text:

    -- two independent substring searches over the whole of
    `research_os_memory/HUMAN_DECISIONS.md`. That is the exact logic this
    module's own comment preserves as a cautionary example, having reproduced
    on 2026-08-16 that it authorizes production for "Gate 6: NOT YET APPROVED"
    and "Gate 5 approved; Gate 6 pending".

    It failed closed today only because that log happens to contain neither
    substring yet, and it is append-only. Two checks of one condition with
    nothing comparing them is the same defect whichever copy is wrong, so
    there is now one.
    """
    gate = ROOT / "scripts" / "md_readiness_gate.py"
    src = gate.read_text(encoding="utf-8")

    # The old form, in any spacing. Its presence anywhere outside the
    # docstring that explains it would mean the second opinion is back.
    body = src.split('"""', 2)[-1] if src.count('"""') >= 2 else src
    assert '"gate 6" not in approval_text' not in body, (
        "scripts/md_readiness_gate.py has gone back to substring-matching "
        "HUMAN_DECISIONS.md for Gate 6")
    assert "approval_text" not in body, (
        "the readiness gate still derives a Gate-6 verdict from prose")

    assert "gate6_decision" in body, (
        "the readiness gate no longer calls the hardened implementation")


def test_both_gate6_callers_share_one_implementation():
    """Same function object, not two functions that agree today."""
    import importlib.util as iu

    gate_path = ROOT / "scripts" / "md_readiness_gate.py"
    spec = iu.spec_from_file_location("readiness_gate_under_test", gate_path)
    gate_mod = iu.module_from_spec(spec)
    sys.modules["readiness_gate_under_test"] = gate_mod
    spec.loader.exec_module(gate_mod)

    delegated = gate_mod.load_md_workflow()

    # Not object identity: loading the same file twice by path gives two module
    # objects with two distinct-but-identical code objects, so `is` fails for a
    # reason that has nothing to do with the claim. The claim is that both
    # callers reach the same function in the same file.
    here = delegated.gate6_decision.__code__
    there = wf.gate6_decision.__code__
    assert (pathlib.Path(here.co_filename).resolve()
            == pathlib.Path(there.co_filename).resolve()), (
        f"the readiness gate reaches gate6_decision in {here.co_filename}, "
        f"these tests exercise {there.co_filename}; the 22 fail-closed cases "
        "above do not constrain what the readiness report says")
    assert here.co_firstlineno == there.co_firstlineno, (
        "same file, different function -- one of them is a second opinion")


def test_prose_approval_does_not_satisfy_the_readiness_gate():
    """The behavioural half, run against the real repository.

    `HUMAN_DECISIONS.md` is left untouched -- a test that edits a decision log
    to prove a point about decision logs is not a test anybody should trust.
    Instead: the hardened checker is asked directly about the most dangerous
    prose there is, and the readiness gate's own report is required to name the
    JSON artifact rather than the log.
    """
    import subprocess

    # The hardened path does not read prose at all, so the most convincing
    # phrasing possible still yields no approval.
    verdict = wf.gate6_decision()
    assert verdict["approved"] is False, (
        "a Gate-6 approval exists in this repository; "
        "tests/test_gate6_decision.py::test_no_gate6_decision_exists_in_repository "
        "should have caught that first")

    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "md_readiness_gate.py")],
        capture_output=True, text=True, cwd=str(ROOT))
    assert proc.returncode == 1, (
        f"the readiness gate did not fail closed; exit {proc.returncode}")
    out = proc.stdout + proc.stderr
    assert "GATE6_DECISION.json" in out, (
        "the readiness gate reports a Gate-6 failure without naming the "
        "artifact a reviewer has to write:\n" + out[-800:])
    assert "HUMAN_DECISIONS" not in out.split("MD READINESS GATE")[-1], (
        "the decision log is named among the FAILURES, which would send a "
        "reviewer to edit prose in order to pass a gate")

def test_the_readiness_gate_delegates_the_smoke_duration_comparison_too():
    """The same defect shape as Gate 6, in the same file, one check above it.

    `scripts/md_readiness_gate.py` carried:

        if float(smoke.get("production_ns", 0.0)) < 0.1:
            failures.append("control smoke production_ns < 0.1")

    `run_md.py` accumulates production time as steps * dt_ns with
    dt_ns = 4.0/1e6, so a COMPLETE 0.1 ns smoke writes
    25000 * 4e-06 = 0.09999999999999999 -- which IS < 0.1. A perfectly valid
    smoke run recorded a readiness failure, and would have done so on the 5090
    the moment the very first stage succeeded.

    `md_workflow.meets_ns_target` already solved this, with integer step
    accounting when available and a 1e-6 ns tolerance otherwise. So the
    readiness report now asks it, as it now asks it about Gate 6.
    """
    gate = ROOT / "scripts" / "md_readiness_gate.py"
    raw = gate.read_text(encoding="utf-8")

    # EXECUTABLE lines only. The fix quotes the line it replaced, in the module
    # docstring and in an inline comment, so that the next reader knows what
    # the delegation is for -- and the first draft of this test matched its own
    # explanation and failed. A check must be aimed at the live code, not at
    # the prose about it.
    body_lines = []
    in_doc = False
    for line in raw.split("\n"):
        if line.count('"""') == 1:
            in_doc = not in_doc
            continue
        if in_doc or line.lstrip().startswith("#"):
            continue
        body_lines.append(line.split("  #")[0])
    body = "\n".join(body_lines)

    assert "meets_ns_target" in body, (
        "the readiness gate no longer delegates the smoke-duration check")

    for broken in ('production_ns", 0.0)) < 0.1',
                   "production_ns', 0.0)) < 0.1"):
        assert broken not in body, (
            "the readiness gate has gone back to the untoleranced literal "
            "comparison, which rejects a complete 0.1 ns smoke run")


def test_a_complete_smoke_run_satisfies_the_duration_target():
    """The arithmetic, asserted rather than described.

    This is the number `run_md.py` actually writes, not a stand-in.
    """
    exact = 25000 * 4e-06
    assert exact < 0.1, (
        "the premise of this test has changed: a complete smoke no longer "
        "writes a value below the literal target, so the bug it guards "
        "against could not occur")

    assert wf.meets_ns_target({"production_ns": exact}, 0.1), (
        "a complete 0.1 ns smoke run does not satisfy its own duration target")

    # And a genuinely short run must still be rejected -- the tolerance is
    # 1e-6 ns, orders of magnitude below any shortfall that matters.
    assert not wf.meets_ns_target({"production_ns": 0.05}, 0.1), (
        "a half-length run was accepted; the tolerance is too wide")

    # Integer step accounting is exact and is preferred when present.
    assert wf.meets_ns_target(
        {"production_steps": 25000, "target_production_steps": 25000,
         "production_ns": exact}, 0.1)
    assert not wf.meets_ns_target(
        {"production_steps": 12500, "target_production_steps": 25000,
         "production_ns": 0.05}, 0.1)
