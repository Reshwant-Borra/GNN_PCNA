"""Apply the frozen extraction policy to every structure in the expanded PCNA scoring run.

The frozen policy -- `independent_mcc_rank_fraction_size_weighted_cluster`, selected on
non-PCNA structures only and hashed in
`artifacts/pre_md_independent_extraction_20260815/frozen_extraction_method.json` -- is
implemented in `scripts/independent_extraction_gate.py`, which hard-codes a single target
(1W60). This script imports that implementation unchanged and runs it per structure, so
nothing about the policy is re-derived or re-tuned here.

Three things come out:

1. **Per structure**, the three-seed primary cluster, their consensus tiers (3/3 CORE,
   >=2/3 SUPPORTED, 1/3 UNCERTAIN), mean and minimum pairwise Jaccard, and whether the
   structure would clear the frozen pre-MD go-gate.

2. **AOH1996 overlap** for each structure -- how many of the known AOH site residues the
   primary cluster recovers. 8GLA is in PCNA fine-tuning, so its overlap is a sanity
   check, never validation.

3. **Cross-conformer score spread.** The model sees one static structure at a time, so
   running it over every deposited PCNA conformer is the cheapest available proxy for the
   ensemble question MD was meant to answer: does the signal at the AOH site, and at the
   frozen 1W60 candidate, depend on which conformer is in front of it? This is
   crystallographic sampling, not dynamics -- deposited conformers are a biased,
   ligand-and-packing-selected sample, not a Boltzmann ensemble. It can show that the
   signal is conformation-dependent. It cannot show that a pocket opens.

Usage
-----
    python scripts/extract_pcna_expanded.py
    python scripts/extract_pcna_expanded.py --scores-dir results/pcna_expanded_2026_12
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from scripts.independent_extraction_gate import (  # noqa: E402
    cluster_selected,
    jaccard,
    load_ca_coords,
    read_csv,
    selected_for_policy,
)

SEEDS = (42, 43, 44)
FROZEN = REPO / "artifacts" / "pre_md_independent_extraction_20260815" / "frozen_extraction_method.json"
DEFAULT_SCORES = REPO / "results" / "pcna_expanded_2026_12"

# The 24 AOH1996 ground-truth residue numbers used by run_v3_inference.py, so the overlap
# column is comparable with the committed 59-structure run.
AOH_GT = {25, 26, 27, 38, 39, 40, 41, 42, 44, 45, 46, 47,
          123, 125, 126, 128, 231, 232, 233, 234, 250, 251, 252, 253}

# The frozen 1W60 candidate, from PROJECT_STATUS.md / final_consensus_pocket_handoff.json.
FROZEN_CANDIDATE_CORE = {25, 26, 38, 39, 40, 41, 42, 44, 45, 46, 47}
FROZEN_CANDIDATE_SUPPORTED = FROZEN_CANDIDATE_CORE | {27, 43, 232, 233, 234}


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_scores(scores_dir: Path, pdb_id: str) -> dict[int, list[dict]] | None:
    out: dict[int, list[dict]] = {}
    for idx, seed in enumerate(SEEDS):
        path = scores_dir / f"run{idx}" / pdb_id / "scores.csv"
        if not path.exists():
            return None
        out[seed] = read_csv(path)
    return out


def residue_numbers(pocket: set[tuple[str, int]]) -> set[int]:
    return {rid for _, rid in pocket}


def pcna_length_chains(rows: list[dict]) -> list[str]:
    """Chains whose residue count is in PCNA's range (200-300 aa).

    The same heuristic `run_v3_inference.py` applies before clustering. The frozen
    `independent_extraction_gate.py` has no equivalent because it was only ever run on
    1W60, where every chain is PCNA. Over a multi-protein complex that omission lets the
    top-ranked cluster land on a partner protein -- observed on the pol-delta holoenzyme
    entries, where the primary cluster sat on the 431-residue POLD2 subunit while PCNA was
    three other chains.
    """
    sizes: dict[str, int] = {}
    for r in rows:
        sizes[r["chain"]] = sizes.get(r["chain"], 0) + 1
    return sorted(c for c, n in sizes.items() if 200 <= n <= 300)


def analyse_structure(pdb_id: str, rows_by_seed: dict[int, list[dict]],
                      policy: dict, restrict_pcna: bool = False) -> dict:
    coords = load_ca_coords(pdb_id)
    ranking = policy["cluster_ranking_rule"]

    restriction: dict | None = None
    if restrict_pcna:
        keep = set(pcna_length_chains(rows_by_seed[SEEDS[0]]))
        restriction = {"applied": bool(keep), "pcna_length_chains": sorted(keep)}
        if keep:
            rows_by_seed = {s: [r for r in rows if r["chain"] in keep]
                            for s, rows in rows_by_seed.items()}
            restriction["n_residues_after"] = len(rows_by_seed[SEEDS[0]])
        else:
            restriction["note"] = ("no chain of PCNA length; rows left unrestricted "
                                   "so the result is not silently empty")

    per_seed: dict[str, dict] = {}
    primaries: list[set[tuple[str, int]]] = []

    for seed in SEEDS:
        rows = rows_by_seed[seed]
        threshold_record = policy["threshold_records_by_seed"][str(seed)]
        policy_stub = {"selection": policy["selection"], "threshold": 0.4, "ranking": ranking}
        selected = selected_for_policy(rows, policy_stub, threshold_record)
        clustered = cluster_selected(rows, selected, coords, ranking)
        primary = clustered["primary"]
        primaries.append(primary)

        by_key = {(r["chain"], r["resid"]): r for r in rows}
        per_seed[str(seed)] = {
            "selected_precluster_n": len(selected),
            "valid_primary_cluster": clustered["valid"],
            "primary_cluster_n": len(primary),
            "primary_cluster": [{"chain": c, "resid": r} for c, r in sorted(primary)],
            "primary_chains": sorted({c for c, _ in primary}),
            "primary_mean_score": (
                statistics.mean(by_key[k]["score"] for k in primary) if primary else None),
            "cluster_count": len(clustered["clusters"]),
            "runner_up_margin": clustered["runner_up_margin"],
            "aoh_overlap_n": len(residue_numbers(primary) & AOH_GT),
            "score_mean_all_residues": statistics.mean(r["score"] for r in rows),
            "score_max": max(r["score"] for r in rows),
        }

    pairwise = [jaccard(primaries[i], primaries[j])
                for i in range(len(primaries)) for j in range(i + 1, len(primaries))]
    counts: dict[tuple[str, int], int] = {}
    for p in primaries:
        for key in p:
            counts[key] = counts.get(key, 0) + 1

    core = sorted(k for k, v in counts.items() if v == 3)
    supported = sorted(k for k, v in counts.items() if v >= 2)
    uncertain = sorted(k for k, v in counts.items() if v == 1)

    all_valid = all(per_seed[str(s)]["valid_primary_cluster"] for s in SEEDS)
    mean_j = statistics.mean(pairwise) if pairwise else 0.0
    min_j = min(pairwise) if pairwise else 0.0

    # The frozen pre-MD go-gate, verbatim from frozen_extraction_method.json.
    gate = {
        "valid_cluster_all_three_seeds": all_valid,
        "mean_pairwise_jaccard_ge_0.50": mean_j >= 0.50,
        "consensus_residues_ge_8": len(supported) >= 8,
        "no_nonpositive_runner_up_margin": all(
            (per_seed[str(s)]["runner_up_margin"] is None)
            or (per_seed[str(s)]["runner_up_margin"] > 0) for s in SEEDS),
    }
    gate["PASS"] = all(gate.values())

    # Scores at the two reference residue sets, independent of clustering.
    reference_site_scores = {}
    for label, resset in (("aoh1996_gt_24", AOH_GT),
                          ("frozen_1w60_candidate_core_11", FROZEN_CANDIDATE_CORE),
                          ("frozen_1w60_candidate_supported_16", FROZEN_CANDIDATE_SUPPORTED)):
        per = {}
        for seed in SEEDS:
            rows = rows_by_seed[seed]
            vals = [r["score"] for r in rows if r["resid"] in resset]
            per[str(seed)] = {
                "n_residues_present": len(vals),
                "mean_score": statistics.mean(vals) if vals else None,
                "max_score": max(vals) if vals else None,
            }
        reference_site_scores[label] = per

    return {
        "per_seed": per_seed,
        "mean_pairwise_jaccard": mean_j,
        "min_pairwise_jaccard": min_j,
        "consensus": {
            "core_3of3": [{"chain": c, "resid": r} for c, r in core],
            "core_3of3_n": len(core),
            "supported_2of3": [{"chain": c, "resid": r} for c, r in supported],
            "supported_2of3_n": len(supported),
            "uncertain_1of3_n": len(uncertain),
            "core_aoh_overlap_n": len(residue_numbers(set(core)) & AOH_GT),
            "supported_aoh_overlap_n": len(residue_numbers(set(supported)) & AOH_GT),
        },
        "frozen_go_gate": gate,
        "reference_site_scores": reference_site_scores,
        "pcna_chain_restriction": restriction,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scores-dir", default=str(DEFAULT_SCORES))
    ap.add_argument("--out", default=None, help="output json (default <scores-dir>/extraction_results.json)")
    ap.add_argument("--restrict-pcna-chains", action="store_true",
                    help="cluster only over chains of PCNA length (200-300 aa), as "
                         "run_v3_inference.py does; without it, a top cluster in a large "
                         "complex can land on a partner protein")
    args = ap.parse_args()

    scores_dir = Path(args.scores_dir)
    if not FROZEN.exists():
        sys.exit(f"frozen extraction policy missing: {FROZEN}")
    policy = json.loads(FROZEN.read_text(encoding="utf-8"))

    scoring_manifest_path = scores_dir / "scoring_manifest.json"
    if not scoring_manifest_path.exists():
        sys.exit(f"missing scoring manifest: {scoring_manifest_path}\n"
                 f"run: python scripts/score_pcna_expanded.py")
    scoring_manifest = json.loads(scoring_manifest_path.read_text(encoding="utf-8"))

    ids = sorted(k for k, v in scoring_manifest["structures"].items()
                 if v.get("status") in ("scored", "already_scored"))
    print(f"Applying frozen policy '{policy['policy_id']}' to {len(ids)} structures\n")

    results: dict = {
        "created_at": utcnow(),
        "frozen_policy_id": policy["policy_id"],
        "frozen_policy_file": str(FROZEN.relative_to(REPO)),
        "pcna_chain_restriction_applied": bool(args.restrict_pcna_chains),
        "scoring_manifest": str(scoring_manifest_path.relative_to(REPO)),
        "claim_status": (
            "Candidate pockets are DBSCAN clusters over high-scoring residues, produced "
            "downstream of a per-residue classifier that was never trained to locate a "
            "pocket as an object. These are prioritized hypotheses, not detections, and "
            "nothing here speaks to whether any site opens."
        ),
        "structures": {},
        "failures": {},
    }

    for n, pdb_id in enumerate(ids, 1):
        rows_by_seed = load_scores(scores_dir, pdb_id)
        if rows_by_seed is None:
            results["failures"][pdb_id] = "score files missing for one or more seeds"
            continue
        try:
            rec = analyse_structure(pdb_id, rows_by_seed, policy,
                                    restrict_pcna=args.restrict_pcna_chains)
        except SystemExit as exc:
            results["failures"][pdb_id] = str(exc)
            print(f"  [{n:>3}/{len(ids)}] {pdb_id}  FAIL ({exc})")
            continue
        except Exception as exc:
            results["failures"][pdb_id] = f"{type(exc).__name__}: {exc}"
            print(f"  [{n:>3}/{len(ids)}] {pdb_id}  FAIL ({type(exc).__name__})")
            continue

        src = scoring_manifest["structures"][pdb_id]
        rec["tier"] = src.get("tier")
        rec["resolution_angstrom"] = src.get("resolution_angstrom")
        rec["assembly_warning"] = src.get("assembly_warning")
        rec["flag"] = src.get("flag")
        results["structures"][pdb_id] = rec

        cons = rec["consensus"]
        print(f"  [{n:>3}/{len(ids)}] {pdb_id}  core {cons['core_3of3_n']:>2}  "
              f"supported {cons['supported_2of3_n']:>2}  "
              f"AOH {cons['supported_aoh_overlap_n']:>2}/24  "
              f"J {rec['mean_pairwise_jaccard']:.3f}  "
              f"{'PASS' if rec['frozen_go_gate']['PASS'] else 'fail'}")

    out_path = Path(args.out) if args.out else scores_dir / "extraction_results.json"
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    # out_path may be given relative to the cwd, which need not sit under the repo.
    try:
        shown = out_path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        shown = str(out_path)
    print(f"\nWrote {shown}  "
          f"({len(results['structures'])} analysed, {len(results['failures'])} failed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
