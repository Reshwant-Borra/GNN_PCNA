"""Score the expanded PCNA structure set with the three frozen PocketGNNXL seeds.

Runs the same code path as `scripts/run_v3_inference.py` -- `parse_pdb` on the raw
deposited file, `build_graph_v2`, ESM2 concatenated to 520 dims, PocketGNNXL forward --
but over every structure in the expanded crawl manifest rather than the 59 in
`results/per_structure/summary_table.csv`, and once per frozen seed (42/43/44) so the
frozen three-seed extraction policy can be applied afterwards.

Output layout mirrors `artifacts/go_prep/seed_stability_scores/` exactly, so the same
reader works on both:

    <out>/run0/<PDB>/scores.csv      seed 42   chain,resid,resname,score,cluster
    <out>/run1/<PDB>/scores.csv      seed 43
    <out>/run2/<PDB>/scores.csv      seed 44
    <out>/scoring_manifest.json      provenance for every structure and checkpoint

ESM2 features are recomputed from the *same* raw file the graph is built from and cached
in `data/esm_features_expanded/`. The existing `data/esm_features/` cache was built from
whichever of raw/processed existed at the time, and a residue-count mismatch between the
embedding and the graph is silently skipped by the old driver -- recomputing removes that
ambiguity instead of inheriting it.

This script scores. It makes no claim about what a score means; a high score is a
residue-level prior, not a pocket and not evidence that a pocket opens.

Usage
-----
    python scripts/score_pcna_expanded.py                        # all manifest structures
    python scripts/score_pcna_expanded.py --only 1W60,8GLA
    python scripts/score_pcna_expanded.py --tier tier1_human
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from scripts.build_esm_features import _load_esm, embed_pdb  # noqa: E402
from src.data_processing.graph_construction import build_graph_v2  # noqa: E402
from src.data_processing.parse_pdb import parse_pdb  # noqa: E402
from src.models import PocketGNNXL  # noqa: E402

RAW = REPO / "data" / "raw"
ESM_DIR = REPO / "data" / "esm_features_expanded"
MANIFEST = REPO / "data" / "raw_intake" / "pcna_expanded_2026_12" / "pcna_expanded_manifest.json"
DEFAULT_OUT = REPO / "results" / "pcna_expanded_2026_12"

SEEDS = (42, 43, 44)
CKPT_FOR_SEED = {s: REPO / "artifacts" / "go_prep" / f"seed_{s}" / "best.ckpt" for s in SEEDS}

# The virtual-node batch-mixing fix landed in commit 84c6aaa on 2026-07-23. A pre-fix
# checkpoint loads strict=True with no error, so the guard in run_v3_inference.py keys on
# file mtime. mtime is a weak proxy -- a copied file gets a new one -- so this script
# records it rather than treating it as proof of training lineage.
VIRTUAL_NODE_FIX_ISO = "2026-07-23T13:48:52-04:00"
VIRTUAL_NODE_FIX_EPOCH = datetime.fromisoformat(VIRTUAL_NODE_FIX_ISO).timestamp()


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_path(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_models() -> dict[int, tuple[PocketGNNXL, dict]]:
    out: dict[int, tuple[PocketGNNXL, dict]] = {}
    for seed in SEEDS:
        ckpt = CKPT_FOR_SEED[seed]
        if not ckpt.exists():
            sys.exit(f"missing frozen checkpoint for seed {seed}: {ckpt}")
        sha = sha256_path(ckpt)
        mtime = ckpt.stat().st_mtime
        meta_path = ckpt.parent / "best_meta.json"
        recorded = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}

        model = PocketGNNXL().eval()
        model.load_state_dict(torch.load(ckpt, map_location="cpu", weights_only=True))

        prov = {
            "path": str(ckpt.relative_to(REPO)),
            "sha256": sha,
            "sha256_matches_recorded": (recorded.get("sha256") == sha) if recorded else None,
            "mtime_iso": datetime.fromtimestamp(mtime).isoformat(),
            "mtime_after_virtual_node_fix": mtime >= VIRTUAL_NODE_FIX_EPOCH,
            "recorded_meta": recorded,
            "virtual_node_fix_caveat": (
                "mtime postdates commit 84c6aaa but mtime is not proof of training lineage; "
                "whether these weights were trained with the per-graph global_mean_pool fix "
                "is an open provenance item (see LITERATURE_REVIEW_AND_POCKET_GAP_2026-08-26 "
                "section 4.7)"
            ),
        }
        print(f"  seed {seed}: {ckpt.relative_to(REPO)}  sha {sha[:16]}  "
              f"recorded-hash-match={prov['sha256_matches_recorded']}")
        out[seed] = (model, prov)
    return out


def esm_features(pdb_id: str, pdb_path: Path, tokenizer, esm_model) -> np.ndarray | None:
    ESM_DIR.mkdir(parents=True, exist_ok=True)
    cache = ESM_DIR / f"{pdb_id}.npy"
    if cache.exists():
        return np.load(cache)
    emb = embed_pdb(pdb_path, tokenizer, esm_model, 480)
    if emb is None:
        return None
    np.save(str(cache), emb)
    return emb


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    ap.add_argument("--only", default=None, help="comma-separated PDB ids")
    ap.add_argument("--tier", default=None, choices=["tier1_human", "tier2_homolog"])
    ap.add_argument("--force", action="store_true", help="rescore structures already done")
    args = ap.parse_args()

    if not MANIFEST.exists():
        sys.exit(f"missing crawl manifest: {MANIFEST}\n"
                 f"run: python scripts/pcna_expanded_crawl.py --tier1")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    structures = manifest["structures"]

    ids = sorted(structures)
    if args.tier:
        ids = [i for i in ids if structures[i].get("tier") == args.tier]
    if args.only:
        want = {s.strip().upper() for s in args.only.split(",")}
        missing = want - set(ids)
        if missing:
            sys.exit(f"--only names ids not in the crawl manifest: {sorted(missing)}")
        ids = [i for i in ids if i in want]

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    print("Loading frozen checkpoints ...")
    models = load_models()
    print(f"PocketGNNXL params: {sum(p.numel() for p in models[42][0].parameters()):,}\n")

    print("Loading ESM2 (esm2_t12_35M_UR50D) ...")
    tokenizer, esm_model = _load_esm("t12")
    print()

    run_manifest: dict = {
        "created_at": utcnow(),
        "purpose": "three-seed PocketGNNXL residue scoring over the expanded PCNA set",
        "claim_status": ("residue-level prioritization only; not pocket detection, not "
                         "evidence of cryptic opening"),
        "crawl_manifest": str(MANIFEST.relative_to(REPO)),
        "crawl_manifest_sha256": sha256_path(MANIFEST),
        "seeds": {str(s): models[s][1] for s in SEEDS},
        "esm_model": "facebook/esm2_t12_35M_UR50D",
        "esm_cache": str(ESM_DIR.relative_to(REPO)),
        "structures": {},
    }
    run_manifest_path = out_dir / "scoring_manifest.json"

    print(f"Scoring {len(ids)} structures x {len(SEEDS)} seeds ...")
    t0 = time.time()
    done = skipped = 0

    for n, pdb_id in enumerate(ids, 1):
        rec: dict = {"tier": structures[pdb_id].get("tier")}
        for key in ("flag", "flag_note", "assembly_warning", "resolution_angstrom",
                    "method", "n_pcna_length_chains", "release_date"):
            if structures[pdb_id].get(key) is not None:
                rec[key] = structures[pdb_id][key]

        pdb_path = RAW / f"{pdb_id}.pdb"
        if not pdb_path.exists():
            rec["status"] = "SKIP_no_raw_pdb"
            run_manifest["structures"][pdb_id] = rec
            print(f"  [{n:>3}/{len(ids)}] {pdb_id}  SKIP (no raw pdb)")
            skipped += 1
            continue

        existing = out_dir / "run0" / pdb_id / "scores.csv"
        if existing.exists() and not args.force:
            rec["status"] = "already_scored"
            run_manifest["structures"][pdb_id] = rec
            print(f"  [{n:>3}/{len(ids)}] {pdb_id}  cached")
            done += 1
            continue

        try:
            residues = parse_pdb(pdb_path)
            data = build_graph_v2(residues)
        except Exception as exc:
            rec["status"] = f"SKIP_graph_failed: {exc}"
            run_manifest["structures"][pdb_id] = rec
            print(f"  [{n:>3}/{len(ids)}] {pdb_id}  SKIP (graph: {str(exc)[:50]})")
            skipped += 1
            continue

        emb = esm_features(pdb_id, pdb_path, tokenizer, esm_model)
        if emb is None:
            rec["status"] = "SKIP_esm_failed"
            run_manifest["structures"][pdb_id] = rec
            print(f"  [{n:>3}/{len(ids)}] {pdb_id}  SKIP (esm)")
            skipped += 1
            continue
        if emb.shape[0] != data.x.shape[0]:
            rec["status"] = f"SKIP_esm_shape {emb.shape[0]} != graph {data.x.shape[0]}"
            run_manifest["structures"][pdb_id] = rec
            print(f"  [{n:>3}/{len(ids)}] {pdb_id}  SKIP (shape {emb.shape[0]}!={data.x.shape[0]})")
            skipped += 1
            continue

        x_xl = torch.cat([data.x, torch.from_numpy(emb).float()], dim=1)

        per_seed_stats = {}
        for idx, seed in enumerate(SEEDS):
            model = models[seed][0]
            with torch.no_grad():
                scores = model(x_xl, data.edge_index, data.edge_attr,
                               data.edge_index_seq, data.edge_attr_seq,
                               data.chain_id).numpy()
            struct_dir = out_dir / f"run{idx}" / pdb_id
            struct_dir.mkdir(parents=True, exist_ok=True)
            # cluster column is written as -1: clustering is the frozen extraction
            # policy's job, applied downstream, not this script's.
            with (struct_dir / "scores.csv").open("w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["chain", "resid", "resname", "score", "cluster"])
                for r, sc in zip(residues, scores):
                    w.writerow([r.chain, r.resid, r.resname, f"{sc:.4f}", -1])
            per_seed_stats[str(seed)] = {
                "score_mean": float(scores.mean()),
                "score_max": float(scores.max()),
                "score_std": float(scores.std()),
            }

        rec["status"] = "scored"
        rec["n_residues"] = len(residues)
        rec["chains"] = sorted({r.chain for r in residues})
        rec["per_seed_score_stats"] = per_seed_stats
        run_manifest["structures"][pdb_id] = rec
        done += 1

        mx = max(v["score_max"] for v in per_seed_stats.values())
        print(f"  [{n:>3}/{len(ids)}] {pdb_id}  {len(residues)} res  max {mx:.3f}")

        if n % 10 == 0:
            run_manifest_path.write_text(json.dumps(run_manifest, indent=2), encoding="utf-8")

    run_manifest["n_scored"] = done
    run_manifest["n_skipped"] = skipped
    run_manifest["elapsed_seconds"] = round(time.time() - t0, 1)
    run_manifest_path.write_text(json.dumps(run_manifest, indent=2), encoding="utf-8")

    print(f"\nScored {done}, skipped {skipped}, in {run_manifest['elapsed_seconds']}s")
    print(f"Manifest: {run_manifest_path.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
