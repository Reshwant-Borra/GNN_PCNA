"""Turn the expanded PCNA extraction results into a readable report.

Reads `extraction_results.json` from `scripts/extract_pcna_expanded.py` and writes a
markdown report plus a flat CSV, answering three questions in this order:

1. Which structures produce a candidate pocket that clears the frozen pre-MD go-gate, and
   where is it?
2. How much of the known AOH1996 site does each candidate recover?
3. Across the deposited PCNA conformers, how much does the score at the AOH site and at
   the frozen 1W60 candidate actually move?

Question 3 is the only genuinely new one. The model reads one static structure, so the
only ensemble it has ever been shown is the set of deposited conformers. A wide spread
means the signal is conformation-dependent; a flat spread means the model is reading
sequence and fold, not conformation -- and in that case running it on more structures of
the same protein cannot produce new information about opening.

Usage
-----
    python scripts/report_pcna_expanded.py
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_DIR = REPO / "results" / "pcna_expanded_2026_12"

SEEDS = ("42", "43", "44")


def fmt(x, nd=3):
    return "-" if x is None else f"{x:.{nd}f}"


def mean_over_seeds(site: dict, key: str = "mean_score"):
    vals = [site[s][key] for s in SEEDS if site.get(s, {}).get(key) is not None]
    return statistics.mean(vals) if vals else None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default=str(DEFAULT_DIR))
    args = ap.parse_args()

    base = Path(args.dir)
    res_path = base / "extraction_results.json"
    if not res_path.exists():
        sys.exit(f"missing {res_path}; run scripts/extract_pcna_expanded.py first")
    res = json.loads(res_path.read_text(encoding="utf-8"))
    structs = res["structures"]
    if not structs:
        sys.exit("no structures in extraction_results.json")

    rows = []
    for pdb, r in sorted(structs.items()):
        cons = r["consensus"]
        aoh = r["reference_site_scores"]["aoh1996_gt_24"]
        cand = r["reference_site_scores"]["frozen_1w60_candidate_core_11"]
        chains = sorted({c for s in SEEDS for c in r["per_seed"][s]["primary_chains"]})
        rows.append({
            "pdb": pdb,
            "tier": r.get("tier"),
            "resolution": r.get("resolution_angstrom"),
            "gate_pass": r["frozen_go_gate"]["PASS"],
            "mean_jaccard": r["mean_pairwise_jaccard"],
            "min_jaccard": r["min_pairwise_jaccard"],
            "core_3of3_n": cons["core_3of3_n"],
            "supported_2of3_n": cons["supported_2of3_n"],
            "core_aoh_overlap": cons["core_aoh_overlap_n"],
            "supported_aoh_overlap": cons["supported_aoh_overlap_n"],
            "primary_chains": ",".join(chains),
            "aoh_site_mean_score": mean_over_seeds(aoh),
            "aoh_site_residues_present": aoh[SEEDS[0]]["n_residues_present"],
            "frozen_candidate_mean_score": mean_over_seeds(cand),
            "score_mean_all_residues": statistics.mean(
                r["per_seed"][s]["score_mean_all_residues"] for s in SEEDS),
            "assembly_warning": r.get("assembly_warning") or "",
            "flag": r.get("flag") or "",
        })

    csv_path = base / "expanded_summary.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    passed = [r for r in rows if r["gate_pass"]]
    best_aoh = sorted(rows, key=lambda r: -r["supported_aoh_overlap"])[:15]

    aoh_scores = [r["aoh_site_mean_score"] for r in rows if r["aoh_site_mean_score"] is not None]
    cand_scores = [r["frozen_candidate_mean_score"] for r in rows
                   if r["frozen_candidate_mean_score"] is not None]
    bg_scores = [r["score_mean_all_residues"] for r in rows]

    def spread(vals):
        if not vals:
            return "n/a"
        return (f"min {min(vals):.3f} / median {statistics.median(vals):.3f} / "
                f"max {max(vals):.3f} / sd {statistics.pstdev(vals):.3f}")

    L: list[str] = []
    L.append("# Expanded PCNA re-scoring — results")
    L.append("")
    L.append(f"**Generated:** {res['created_at']}")
    L.append(f"**Frozen policy:** `{res['frozen_policy_id']}`")
    L.append(f"**Structures analysed:** {len(rows)}  ·  **failed:** {len(res.get('failures', {}))}")
    L.append("")
    L.append("> " + res["claim_status"].replace("\n", " "))
    L.append("")

    L.append("## 1. Candidate pockets that clear the frozen pre-MD gate")
    L.append("")
    L.append(f"{len(passed)} of {len(rows)} structures clear it "
             f"(valid cluster in all three seeds, mean pairwise Jaccard >= 0.50, "
             f">= 8 consensus residues, no non-positive runner-up margin).")
    L.append("")
    if passed:
        L.append("| PDB | chains | core 3/3 | supported >=2/3 | mean J | min J | AOH overlap | res (A) |")
        L.append("|---|---|---:|---:|---:|---:|---:|---:|")
        for r in sorted(passed, key=lambda r: -r["supported_aoh_overlap"]):
            L.append(f"| {r['pdb']} | {r['primary_chains']} | {r['core_3of3_n']} | "
                     f"{r['supported_2of3_n']} | {fmt(r['mean_jaccard'])} | "
                     f"{fmt(r['min_jaccard'])} | {r['supported_aoh_overlap']}/24 | "
                     f"{fmt(r['resolution'], 2)} |")
    L.append("")

    L.append("## 2. AOH1996 site recovery")
    L.append("")
    L.append("Overlap between the three-seed consensus pocket and the 24 AOH1996 "
             "ground-truth residue numbers. 8GLA and 8GL9 are PCNA fine-tuning structures, "
             "so their numbers are sanity checks and not validation.")
    L.append("")
    L.append("| PDB | supported overlap | core overlap | chains | gate | flag |")
    L.append("|---|---:|---:|---|---|---|")
    for r in best_aoh:
        L.append(f"| {r['pdb']} | {r['supported_aoh_overlap']}/24 | {r['core_aoh_overlap']}/24 | "
                 f"{r['primary_chains']} | {'PASS' if r['gate_pass'] else 'fail'} | "
                 f"{r['flag']} |")
    L.append("")
    hi = [r for r in rows if r["supported_aoh_overlap"] >= 5]
    L.append(f"Structures recovering >=5 AOH residues: **{len(hi)}** of {len(rows)}.")
    L.append("")

    L.append("## 3. Cross-conformer score spread")
    L.append("")
    L.append("Mean residue score over each reference residue set, averaged across the three "
             "frozen seeds, one value per deposited structure.")
    L.append("")
    L.append("| residue set | spread across structures |")
    L.append("|---|---|")
    L.append(f"| AOH1996 site (24 residues) | {spread(aoh_scores)} |")
    L.append(f"| frozen 1W60 candidate core (11 residues) | {spread(cand_scores)} |")
    L.append(f"| whole-protein background | {spread(bg_scores)} |")
    L.append("")
    if aoh_scores and bg_scores:
        contrast = [a - b for a, b in zip(aoh_scores, bg_scores)]
        L.append(f"AOH site minus whole-protein background, per structure: {spread(contrast)}")
        L.append("")
        L.append("A consistently positive contrast means the model concentrates signal at the "
                 "AOH site in most conformers — foreground-versus-background, the same quantity "
                 "the recorded `disc_score` measures. It is **not** an apo-versus-holo "
                 "discriminator and does not indicate opening.")
    L.append("")

    L.append("## Interpretation limits")
    L.append("")
    L.append("- Deposited conformers are a ligand- and crystal-packing-selected sample, not a "
             "thermodynamic ensemble. Spread here bounds what static scoring can see; it does "
             "not substitute for the MD that remains unrun.")
    L.append("- Structures carrying an `assembly_warning` in the crawl manifest do not contain "
             "a complete PCNA ring in the deposited file. A two-subunit interface pocket cannot "
             "appear in a single-chain entry, so an absent cluster there is uninformative.")
    L.append("- The candidate pocket is a DBSCAN cluster computed after the fact. The network "
             "receives no gradient from it and was never trained to delimit a pocket.")
    L.append("")
    L.append(f"Flat table: `{csv_path.relative_to(REPO).as_posix()}`")
    L.append("")

    md_path = base / "EXPANDED_PCNA_REPORT.md"
    md_path.write_text("\n".join(L), encoding="utf-8")

    print(f"Wrote {md_path.relative_to(REPO)}")
    print(f"Wrote {csv_path.relative_to(REPO)}")
    print()
    print(f"gate PASS: {len(passed)}/{len(rows)}   AOH overlap >=5: {len(hi)}/{len(rows)}")
    print(f"AOH site score spread:  {spread(aoh_scores)}")
    print(f"background spread:      {spread(bg_scores)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
