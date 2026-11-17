#!/usr/bin/env python3
"""Fail-closed MD readiness gate for GNN-PCNA production MD.

GATE 6 IS NOT RE-IMPLEMENTED HERE. It is delegated to
`md_validation_4070/md_workflow.py`, which is what `./md.sh production`
actually consults, so this report cannot disagree with the thing that holds the
GPU time.

It used to disagree. Until 2026-11-16 this file carried:

    if "gate 6" not in approval_text or "approved" not in approval_text:
        failures.append("human Gate-6 approval not recorded")

-- two independent substring searches over the whole of
`research_os_memory/HUMAN_DECISIONS.md`, lowercased. That is the exact logic
`md_workflow.py` preserves **in a comment, as a cautionary example**, having
reproduced on 2026-08-16 that it authorizes production for both
"Gate 6: NOT YET APPROVED" and "Gate 5 approved; Gate 6 pending". The hardened
check replaced it there in August; this copy was never updated, so the
repository held two Gate-6 checks and one of them was the known-bad version.

That it failed closed today was luck, not design: `HUMAN_DECISIONS.md` happens
to contain neither substring yet, and it is an append-only log that will grow.

Two checks of one condition, where nothing compares them, is the same defect
shape either way round. The fix is to have one.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MD = ROOT / "md_validation_4070"


def load_md_workflow():
    """Import `md_validation_4070/md_workflow.py` by path.

    It is a script beside the MD package, not an importable module, so this
    mirrors how `tests/test_gate6_decision.py` loads the same file -- the point
    being that the test and this report exercise one implementation.
    """
    path = MD / "md_workflow.py"
    spec = importlib.util.spec_from_file_location("md_workflow_for_gate", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["md_workflow_for_gate"] = mod
    spec.loader.exec_module(mod)
    return mod


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def git_dirty() -> str:
    try:
        return subprocess.check_output(["git", "-C", str(ROOT), "status", "--short"], text=True).strip()
    except Exception as exc:
        return f"UNKNOWN: {exc}"


def main() -> int:
    failures: list[str] = []
    warnings: list[str] = []

    # Loaded ONCE, up front, because two checks below delegate to it: the smoke
    # duration comparison and Gate 6. Both used to be reimplemented here, and
    # both reimplementations were the version `md_workflow.py` documents as
    # broken. If it cannot be loaded, every check that depends on it fails
    # closed rather than silently falling back to the broken literal.
    wf = None
    wf_error: str | None = None
    try:
        wf = load_md_workflow()
    except Exception as exc:  # noqa: BLE001 -- any failure here is fail-closed
        wf_error = f"{type(exc).__name__}: {exc}"
        failures.append(
            f"cannot load md_validation_4070/md_workflow.py ({wf_error}); "
            "the smoke-duration and Gate-6 verdicts below are delegated to it, "
            "so this report fails closed rather than guessing")

    pocket_path = MD / "pockets" / "final_consensus_1w60_20260815.json"
    if not pocket_path.exists():
        failures.append(f"missing canonical pocket: {pocket_path}")
    else:
        pocket = load(pocket_path)
        for key in ("pocket_name", "pocket_residues_resseq", "core_3of3", "fringe_2of3", "uncertain_fringe_1of3", "apo_pdb", "control_pdb"):
            if key not in pocket:
                failures.append(f"pocket missing required key: {key}")
        if len(pocket.get("core_3of3", [])) != 11:
            failures.append("core_3of3 does not contain 11 residues")
        if len(pocket.get("pocket_residues_resseq", [])) != 16:
            failures.append("supported >=2/3 pocket_residues_resseq does not contain 16 residues")

    for rel in (
        "MD_SCIENTIFIC_QUESTION.md",
        "MD_ASSUMPTION_AND_SOURCE_AUDIT.md",
        "PREVIOUS_MD_FAILURES_AND_PREVENTIONS.md",
        "MD_STRUCTURE_VALIDATION_REPORT.md",
        "PCNA_CHAIN_AND_RESIDUE_MAPPING.md",
        "POSITIVE_CONTROL_SPECIFICATION.md",
        "MD_PARAMETER_AUDIT.md",
        "EQUILIBRATION_ACCEPTANCE_CRITERIA.json",
        "CONTROL_SMOKE_TEST_REPORT.md",
        "MD_ANALYSIS_VALIDATION_REPORT.md",
        "FROZEN_MD_ANALYSIS_PROTOCOL.json",
        "MD_REPLICATE_AND_DURATION_PLAN.md",
        "MD_READINESS_REPORT.md",
        "GATE6_PACKET_FINAL_PRE_MD_READINESS.md",
    ):
        if not (MD / rel).exists():
            failures.append(f"missing required report/artifact: md_validation_4070/{rel}")

    protocol = MD / "FROZEN_MD_ANALYSIS_PROTOCOL.json"
    protocol_hash = MD / "FROZEN_MD_ANALYSIS_PROTOCOL.sha256"
    if protocol.exists() and protocol_hash.exists():
        recorded = protocol_hash.read_text(encoding="utf-8").split()[0]
        actual = sha256(protocol)
        if recorded != actual:
            failures.append(f"frozen analysis hash mismatch: recorded {recorded}, actual {actual}")
    else:
        failures.append("frozen analysis protocol/hash missing")

    structure_json = MD / "MD_STRUCTURE_VALIDATION.json"
    if structure_json.exists():
        structure = load(structure_json)
        for pdb_id in ("1W60", "8GLA"):
            try:
                audit = structure["preflight_min5000"][pdb_id]["prep_audit"]
                done = structure["preflight_min5000"][pdb_id]["done"]
                if len(audit["final_chains"]) != 3:
                    failures.append(f"{pdb_id} preflight did not produce 3 final chains")
                if not str(done.get("sanity_gate", "")).startswith("passed"):
                    failures.append(f"{pdb_id} minimization sanity gate did not pass")
                if done.get("minimization") is None:
                    failures.append(f"{pdb_id} minimization metadata missing")
            except KeyError as exc:
                failures.append(f"{pdb_id} structure validation missing key: {exc}")
    else:
        failures.append("machine-readable structure validation missing")

    status_path = MD / "md_readiness_status.json"
    if status_path.exists():
        status = load(status_path)
        if status.get("md_ready") is True:
            warnings.append("md_readiness_status.json claims md_ready=true; verifying independent gates")
    else:
        failures.append("md_readiness_status.json missing")

    smoke_done = MD / "outputs" / "8GLA" / "rep01" / "DONE.json"
    if not smoke_done.exists():
        failures.append("exact control smoke DONE.json missing in md_validation_4070/outputs/8GLA/rep01")
    else:
        smoke = load(smoke_done)
        # DELEGATED, like Gate 6 above, and for the same reason. This line was:
        #
        #     if float(smoke.get("production_ns", 0.0)) < 0.1:
        #
        # `run_md.py` accumulates production time as steps * dt_ns with
        # dt_ns = 4.0/1e6, so a COMPLETE 0.1 ns smoke writes
        # 25000 * 4e-06 = 0.09999999999999999, which IS < 0.1. A perfectly
        # valid smoke run failed its own gate, and would have done so on the
        # 5090 the moment the first stage succeeded.
        #
        # `md_workflow.meets_ns_target` already solves this -- integer step
        # accounting when available, a 1e-6 ns tolerance otherwise, with a
        # comment explaining the arithmetic. A genuinely truncated run still
        # fails, by orders of magnitude more than the tolerance.
        if wf is None:
            # The load failure is already a failure above; do not re-fail, and
            # do not substitute the literal this comment exists to replace.
            ok_duration = False
        else:
            ok_duration = wf.meets_ns_target(smoke, 0.1)
        if wf is not None and not ok_duration:
            failures.append(
                f"control smoke did not reach 0.1 ns "
                f"(production_ns={smoke.get('production_ns')!r})")
        if not str(smoke.get("sanity_gate", "")).startswith("passed"):
            failures.append("control smoke sanity gate did not pass")

    analysis_summary = MD / "outputs" / "analysis" / "summary.json"
    if not analysis_summary.exists():
        failures.append("trajectory analysis summary missing")
    else:
        summary = load(analysis_summary)
        if summary.get("pbc_artifact_suspected_any"):
            failures.append("analysis reports PBC artifact")

    control_report = MD / "CONTROL_INTERPRETABILITY_REPORT.md"
    if not control_report.exists():
        failures.append("control interpretability report missing")
    elif "CONTROL INTERPRETABLE: PASS" not in control_report.read_text(encoding="utf-8"):
        failures.append("control interpretability is not PASS")

    # Gate 6, delegated. See the module docstring for what this replaced.
    if wf is None:
        pass  # already reported at the top; one failure per cause
    else:
        try:
            verdict = wf.gate6_decision()
        except Exception as exc:  # noqa: BLE001 -- fail closed on any error
            failures.append(
                f"Gate-6 could not be evaluated ({type(exc).__name__}: {exc}); "
                "failing closed. The decision lives in "
                "md_validation_4070/GATE6_DECISION.json and is read by "
                "md_validation_4070/md_workflow.py")
        else:
            if not verdict["approved"]:
                reasons = verdict.get("reasons") or ["no reason reported"]
                failures.append("human Gate-6 approval not recorded: "
                                + "; ".join(str(r) for r in reasons))

    # The prose log is still worth keeping, and is still NOT an authorization.
    # Reported as a warning so that an approval granted in JSON without a
    # corresponding entry in the decision log is visible, without ever letting
    # prose grant anything.
    human_decisions = ROOT / "research_os_memory" / "HUMAN_DECISIONS.md"
    if not human_decisions.exists():
        warnings.append("research_os_memory/HUMAN_DECISIONS.md is missing; the "
                        "decision log is the human-readable record beside the "
                        "machine-readable Gate-6 artifact")
    elif "gate 6" not in human_decisions.read_text(
            encoding="utf-8", errors="replace").lower():
        warnings.append("HUMAN_DECISIONS.md mentions no Gate 6 entry. This is "
                        "NOT a gate: prose cannot carry an authorization. It "
                        "means the human-readable log is out of step with "
                        "GATE6_DECISION.json")

    dirty = git_dirty()
    if dirty:
        failures.append("git worktree is dirty; production provenance would be ambiguous")

    if warnings:
        print("WARNINGS:")
        for item in warnings:
            print(f"- {item}")
    if failures:
        print("MD READINESS GATE: FAIL")
        for item in failures:
            print(f"- {item}")
        return 1
    print("MD READINESS GATE: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
