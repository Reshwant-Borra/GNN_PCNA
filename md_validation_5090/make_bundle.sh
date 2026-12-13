#!/usr/bin/env bash
# Build the standalone 5090 handoff bundle.
#
# WHY THIS EXISTS
# ---------------
# The person with the 5090 is not a collaborator on this repository and should
# not need to be. This produces one tar.gz containing everything required to
# run the MD validation and nothing else: the original md_validation_4070/
# pipeline unmodified, md_validation_5090/ (the Blackwell CUDA floor and the
# preflight gate), md.sh, and the two files outside those directories that the
# production gate reads --
#
#   scripts/md_readiness_gate.py          (run by md_workflow.py production-gate)
#   research_os_memory/HUMAN_DECISIONS.md (searched for the Gate-6 approval)
#
# -- which a copy of md_validation_4070/ alone would silently lack.
#
# The bundle is committed as its own git repository on purpose. The readiness
# gate records provenance with `git rev-parse HEAD` and fails production when
# `git status --short` is non-empty; outside a repository that command errors,
# and the gate reads the error text as a dirty worktree, blocking production
# with a reason that is not the real one. One commit makes the check mean what
# it says, and BUNDLE_PROVENANCE.json ties that commit to the source commit.
#
# Trajectories are NOT included: md_validation_4070/outputs/ is excluded and
# structures are downloaded from RCSB on first use.
#
# USAGE
#     ./md_validation_5090/make_bundle.sh [OUTPUT_DIR]
#
# OUTPUT_DIR defaults to the current directory. Writes
# pcna_md_5090_bundle.tar.gz and prints its sha256.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
OUT_DIR="$(cd "${1:-$PWD}" && pwd)"
NAME="pcna_md_5090"
STAGE="$(mktemp -d)"
B="$STAGE/$NAME"

trap 'rm -rf "$STAGE"' EXIT

die() { printf '[make_bundle] %s\n' "$*" >&2; exit 1; }

for req in "$ROOT/md.sh" "$ROOT/md_validation_4070" "$ROOT/md_validation_5090" \
           "$ROOT/scripts/md_readiness_gate.py" \
           "$ROOT/research_os_memory/HUMAN_DECISIONS.md"; do
  [[ -e "$req" ]] || die "missing from the source tree: $req"
done

SRC_COMMIT="$(git -C "$ROOT" rev-parse HEAD 2>/dev/null || echo UNKNOWN)"
[[ "$SRC_COMMIT" == UNKNOWN ]] && die "cannot read the source commit; run this inside the repository."

mkdir -p "$B/scripts" "$B/research_os_memory"
cp "$ROOT/md.sh" "$B/"
cp "$ROOT/scripts/md_readiness_gate.py" "$B/scripts/"
cp "$ROOT/research_os_memory/HUMAN_DECISIONS.md" "$B/research_os_memory/"

copy_tree() {  # $1 = dir name under ROOT; excludes caches and outputs
  mkdir -p "$B/$1"
  ( cd "$ROOT/$1" && tar -cf - --exclude='__pycache__' --exclude='outputs' \
                               --exclude='*.pyc' . ) | ( cd "$B/$1" && tar -xf - )
}
copy_tree md_validation_4070
copy_tree md_validation_5090

chmod +x "$B/md.sh" "$B/md_validation_5090/run_5090.sh" \
         "$B/md_validation_5090/make_bundle.sh" "$B/md_validation_4070/run_in_tmux.sh" 2>/dev/null || true

cat > "$B/.gitignore" <<'EOF'
# Trajectories, checkpoints and analysis products are generated on this machine.
md_validation_4070/outputs/
__pycache__/
*.pyc
EOF

cat > "$B/.gitattributes" <<'EOF'
# Keep LF endings everywhere. This bundle is unpacked on Windows as often as on
# Linux, and md.sh / run_5090.sh / run_in_tmux.sh are bash: one CRLF line ending
# makes bash fail with an unreadable error ($'\r': command not found). Without
# this, a checkout on a machine with core.autocrlf=true rewrites them silently.
* text=auto eol=lf
*.py text eol=lf
*.sh text eol=lf
*.json text eol=lf
*.md text eol=lf
EOF

python - "$B" "$SRC_COMMIT" <<'PY'
import json, sys, datetime, pathlib
b, commit = pathlib.Path(sys.argv[1]), sys.argv[2]
(b / "BUNDLE_PROVENANCE.json").write_text(json.dumps({
    "what": "Standalone hardware-handoff bundle of the PCNA MD validation "
            "pipeline, for an RTX 5090 (Blackwell, sm_120).",
    "source_repository": "GNN_PCNA (private; the recipient does not clone it)",
    "source_commit": commit,
    "bundled_on": datetime.date.today().isoformat(),
    "contents": [
        "md.sh",
        "md_validation_4070/  (the original validated pipeline, unmodified)",
        "md_validation_5090/  (Blackwell CUDA floor + preflight gate, added)",
        "scripts/md_readiness_gate.py  (required by the production gate)",
        "research_os_memory/HUMAN_DECISIONS.md  (read by the production gate)",
    ],
    "excluded": [
        "md_validation_4070/outputs/  (nothing has been run; trajectories are "
        "generated locally and structures download from RCSB on first use)",
        "the rest of the research repository (model training, paper, data) "
        "-- not needed to run MD",
    ],
    "why_this_is_a_git_repository":
        "scripts/md_readiness_gate.py records provenance with `git rev-parse "
        "HEAD` and fails production when `git status --short` is non-empty. "
        "Outside a repository that call errors and the gate reads the error "
        "string as a dirty worktree, blocking production for a reason that is "
        "not the real one. One commit makes the check meaningful; HEAD here is "
        "traceable to source_commit above.",
}, indent=2) + "\n", encoding="utf-8")
print("[make_bundle] wrote BUNDLE_PROVENANCE.json")
PY

cd "$B"
git init -q .
git config core.autocrlf false
git config user.name "PCNA MD bundle"
git config user.email "noreply@example.invalid"
git add -A
git -c commit.gpgsign=false commit -q -m "PCNA MD validation: standalone 5090 handoff bundle

Pipeline from GNN_PCNA @ $SRC_COMMIT, unmodified, plus md_validation_5090/
(Blackwell CUDA floor and preflight gate). See BUNDLE_PROVENANCE.json."
[[ -z "$(git status --short)" ]] || die "bundle worktree is not clean after commit"

# The frozen analysis protocol must survive the copy byte for byte, or results
# from this card are not comparable to the originals.
python - <<'PY'
import hashlib, pathlib, sys
md = pathlib.Path("md_validation_4070")
rec = (md / "FROZEN_MD_ANALYSIS_PROTOCOL.sha256").read_text().split()[0]
act = hashlib.sha256((md / "FROZEN_MD_ANALYSIS_PROTOCOL.json").read_bytes()).hexdigest()
print(f"[make_bundle] frozen protocol: {'MATCH' if rec == act else 'MISMATCH'} {act}")
sys.exit(0 if rec == act else 1)
PY

cd "$STAGE"
TARBALL="$OUT_DIR/${NAME}_bundle.tar.gz"
tar -czf "$TARBALL" "$NAME"
printf '[make_bundle] wrote %s (%s bytes)\n' "$TARBALL" "$(wc -c < "$TARBALL")"
printf '[make_bundle] sha256 %s\n' "$(python -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$TARBALL")"
printf '[make_bundle] source commit %s\n' "$SRC_COMMIT"
