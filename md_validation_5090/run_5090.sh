#!/usr/bin/env bash
# Drive the PCNA MD validation on an RTX 5090.
#
# WHAT THIS IS
# ------------
# A thin front end for the existing, validated ./md.sh. It adds exactly two
# things and changes nothing scientific:
#
#   1. a HARD PREFLIGHT GATE -- preflight_5090.py must pass before any stage
#      that costs GPU hours is allowed to start, because the Blackwell failure
#      mode (nvrtc cannot compile for sm_120) survives every cheap check and
#      only surfaces minutes into a run;
#   2. environment plumbing -- it points ./md.sh at the pcna-md-5090 conda
#      environment via the PCNA_MD_PYTHON / PCNA_MD_CONDA_ENV hooks that
#      md.sh already honours.
#
# It does NOT copy, fork or edit md_validation_4070/. Every stage, gate,
# authorization file and the frozen analyzer are the originals, run unchanged,
# so the protocol sha256 still matches and results stay comparable to anything
# produced on the 4070.
#
# USAGE
#     ./md_validation_5090/run_5090.sh preflight     # checks only, no MD
#     ./md_validation_5090/run_5090.sh smoke         # 0.1 ns, ~minutes
#     ./md_validation_5090/run_5090.sh benchmark     # REAL ns/day, short
#     ./md_validation_5090/run_5090.sh control5      # 3 x 5 ns
#     ./md_validation_5090/run_5090.sh production    # gated 3x100 + 3x100 ns
#     ./md_validation_5090/run_5090.sh status | attach | analyze | bundle
#
# Anything not listed above is passed straight through to ./md.sh.
#
# RUN THEM IN THAT ORDER. smoke before benchmark before control5 before
# production is not ceremony: control5 is the control-first validation that
# Gate 6 reads, and production refuses to start without it.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
MDSH="$ROOT/md.sh"
ENV_NAME="${PCNA_MD_CONDA_ENV:-pcna-md-5090}"
PREFLIGHT="$HERE/preflight_5090.py"
STAMP="$HERE/.preflight_passed.json"

die() { printf '\n[run_5090] %s\n' "$*" >&2; exit 1; }
say() { printf '[run_5090] %s\n' "$*"; }

[[ -x "$MDSH" || -f "$MDSH" ]] || die "cannot find md.sh at $MDSH.
Run this from inside the GNN_PCNA repository."

usage() {
  sed -n '2,40p' "${BASH_SOURCE[0]}" | sed 's|^#\{0,1\} \{0,1\}||'
}

# Usage BEFORE environment resolution. Someone typing this with no arguments,
# or with --help, is asking what it does -- answering with a conda error is
# the wrong first impression and tells them nothing.
case "${1:-}" in
  ""|-h|--help|help) usage; exit 0 ;;
esac

# ---------------------------------------------------------------------------
# Find the environment's python. Mirrors md.sh's own resolution order so the
# two cannot disagree about which interpreter is in use.
# ---------------------------------------------------------------------------
resolve_python() {
  if [[ -n "${PCNA_MD_PYTHON:-}" && -x "${PCNA_MD_PYTHON:-}" ]]; then
    printf '%s\n' "$PCNA_MD_PYTHON"; return
  fi
  if [[ "${CONDA_DEFAULT_ENV:-}" == "$ENV_NAME" && -n "${CONDA_PREFIX:-}" \
        && -x "$CONDA_PREFIX/bin/python" ]]; then
    printf '%s\n' "$CONDA_PREFIX/bin/python"; return
  fi
  # not activated: look for the env without needing `conda activate`
  local base
  if base="$(conda info --base 2>/dev/null)"; then
    if [[ -x "$base/envs/$ENV_NAME/bin/python" ]]; then
      printf '%s\n' "$base/envs/$ENV_NAME/bin/python"; return
    fi
  fi
  if [[ -n "${CONDA_PREFIX:-}" && -x "$CONDA_PREFIX/bin/python" ]]; then
    printf '%s\n' "$CONDA_PREFIX/bin/python"; return
  fi
  return 1
}

if ! PYTHON_BIN="$(resolve_python)"; then
  die "could not find the '$ENV_NAME' environment.
Create it once:
    conda env create -f $HERE/environment_5090.yml
    conda activate $ENV_NAME
Or point me at an interpreter directly:
    PCNA_MD_PYTHON=/path/to/python $0 $*"
fi

export PCNA_MD_PYTHON="$PYTHON_BIN"
export PCNA_MD_CONDA_ENV="$ENV_NAME"

# ---------------------------------------------------------------------------
# The preflight gate.
# ---------------------------------------------------------------------------
# Stages that cost real GPU time. `preflight`, `estimates`, `status`,
# `gate6`, `attach`, `analyze` and `bundle` do not need the gate: analysis and
# bundling run on trajectories that already exist, and blocking them behind a
# GPU check would stop you salvaging results from a machine whose driver has
# since changed.
needs_gpu() {
  case "$1" in
    smoke|control5|benchmark|production) return 0 ;;
    *) return 1 ;;
  esac
}

run_preflight() {
  say "running preflight (no simulation)"
  "$PYTHON_BIN" "$PREFLIGHT" --json "$STAMP" "$@"
}

gate_preflight() {
  local stage="$1"
  if [[ "${PCNA_MD_SKIP_PREFLIGHT:-0}" == "1" ]]; then
    say "WARNING: PCNA_MD_SKIP_PREFLIGHT=1, gate bypassed for '$stage'."
    say "If this run dies with an nvrtc or sm_120 error, that is why."
    return 0
  fi
  if [[ -f "$STAMP" ]] && "$PYTHON_BIN" - "$STAMP" <<'PY'
import json, sys
try:
    sys.exit(0 if json.load(open(sys.argv[1]))["verdict"] == "PASSED" else 1)
except Exception:
    sys.exit(1)
PY
  then
    say "preflight already passed (per $(basename "$STAMP")); re-checking the GPU only"
    # Cheap re-check: the card can vanish between runs (driver update, someone
    # else's process, a different machine sharing the filesystem). Skipping
    # the benchmark keeps this to a couple of seconds.
    run_preflight --no-benchmark >/dev/null 2>&1 || {
      say "the quick re-check FAILED; running it again in full so you can see why"
      run_preflight --no-benchmark || true
      die "preflight no longer passes. Something about this machine changed
since the stamp was written. Fix it, then re-run."
    }
    return 0
  fi
  say "no passing preflight on record -- running it now before '$stage'"
  run_preflight || die "preflight failed, so '$stage' was NOT started.
Nothing was simulated and no GPU time was spent. Fix the FAIL lines above.
To override deliberately (you will almost certainly regret it):
    PCNA_MD_SKIP_PREFLIGHT=1 $0 $stage"
}

# ---------------------------------------------------------------------------

cmd="${1:-}"
shift || true

case "$cmd" in
  preflight)
    run_preflight "$@"
    ;;
  production)
    gate_preflight production
    cat <<'WARN'

[run_5090] PRODUCTION is 6 x 100 ns. Before you start it:
  * `./md_validation_5090/run_5090.sh benchmark` gives the REAL ns/day for
    this system on this card. Multiply: 600 ns total. If that is more wall
    clock than the machine is available for, stop now -- the stages are
    resumable, but an abandoned run still wastes the hours it ran.
  * `./md.sh estimates` gives the disk the trajectories will need. Check it
    against `df -h` on the volume holding md_validation_4070/outputs.
  * Control (8GLA) and candidate (apo) write to SEPARATE directory trees, so
    they could in principle run side by side on 32 GB of VRAM. This script
    runs them SEQUENTIALLY, as md.sh always has. Two processes on one card
    share SMs, so the gain is well under 2x, and each one independently
    checks its own storage margin -- so together they can overrun a disk that
    either alone would fit. Sequential is the validated path; the scheduling
    change is not worth risking a 600 ns run over.

WARN
    read -r -p "[run_5090] Type the word production to continue: " ans
    [[ "$ans" == "production" ]] || die "not confirmed; nothing started."
    exec "$MDSH" production "$@"
    ;;
  smoke|control5|benchmark)
    gate_preflight "$cmd"
    exec "$MDSH" "$cmd" "$@"
    ;;
  *)
    if needs_gpu "$cmd"; then gate_preflight "$cmd"; fi
    exec "$MDSH" "$cmd" "$@"
    ;;
esac
