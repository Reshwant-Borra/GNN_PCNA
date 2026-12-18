"""Decompose the "AOH1996 site" into its actual sub-sites and measure whether
each one is open in every PCNA conformer we hold.

Why this exists
---------------
The project's ground truth, AOH_GT, is a 24-residue set defined as "residues
within 6 A of any ZQZ heavy atom in 8GLA".  That set is not one pocket.  8GLA
contains SIX copies of AOH1996, three per subunit, and each copy contacts only
one chain.  AOH_GT is exactly the union of the three copies' contact shells on a
single subunit - verified here, not assumed.  The same three-copy arrangement is
reproduced independently in 8GL9 (2.81 A) and 9O6R (2.87 A), so it is not an
artifact of 8GLA's 3.77 A resolution.

That matters for two reasons:

1. Every "recovers N/24 AOH residues" statement in this project is scored
   against a label that merges three binding sites spanning three separate
   sequence regions (25-47, 123-128, 231-253).  The number is not wrong, but it
   does not mean what "pocket recovery" normally means.

2. "Is the pocket open?" has to be asked per sub-site.  PocketGNNXL cannot
   answer it at all - its score is a function of sequence and fold, and is flat
   across conformers (CV 5.8 % over 104 structures).  Geometry can answer it,
   with no network involved: superpose a conformer onto the reference, carry one
   ligand copy into its frame, strip heteroatoms, and measure whether the
   molecule would fit without steric clash.

Controls
--------
The reference's own chain A is scored by self-superposition and must come out
fully accommodated.  Two further co-crystals of the same series, solved
independently at better resolution, must also come out open.  Apo structures
must clash if the site is genuinely cryptic.

Outputs one JSON with, per structure, per PCNA chain, per sub-site:
  fit_fraction          fraction of ligand heavy atoms with >= 3.0 A clearance
  min_clearance_A       closest approach of any ligand atom to protein
  n_clash               ligand atoms inside 3.0 A
  partner_occlusion     fit lost to non-PCNA chains (occlusion, not conformation)
"""
from __future__ import annotations

import argparse
import json
import sys
import warnings
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

warnings.filterwarnings("ignore")

from Bio.PDB import PDBParser, Superimposer

REPO = Path(__file__).resolve().parents[1]

SOLVENT = {
    "HOH", "DOD", "WAT", "SO4", "PO4", "GOL", "EDO", "PEG", "MPD", "DMS",
    "ACT", "FMT", "CL", "NA", "K", "MG", "CA", "ZN", "MN", "NO3", "IOD",
    "BR", "TRS", "EPE", "IMD", "CIT", "TLA", "PGE", "1PE", "P6G", "BME",
    "DTT", "NH4", "ACY", "MES", "CAC", "FLC", "SIN", "UNX", "UNL",
}

AOH_GT = {25, 26, 27, 38, 39, 40, 41, 42, 44, 45, 46, 47,
          123, 125, 126, 128, 231, 232, 233, 234, 250, 251, 252, 253}

IDCL = set(range(118, 136))      # flexible loop, excluded from superposition
CLASH = 3.0                      # heavy-atom centres closer than this clash
MIN_ALIGN_CA = 150
MAX_ALIGN_RMSD = 2.0             # above this the superposition is meaningless

# Sub-site names, assigned from the reference copies' contact shells.
SUBSITE_NAMES = {
    "S1_250s": {44, 45, 46, 47, 234, 250, 251, 252},
    "S2_230s": {231, 232, 233, 234, 252, 253},
    "S3_front": {25, 26, 27, 38, 39, 40, 41, 42, 44, 123, 125, 126},
}


def pcna_chains(model) -> list:
    return [ch.id for ch in model
            if 200 <= sum(1 for r in ch if r.id[0] == " " and "CA" in r) <= 300]


def ca_map(chain) -> dict:
    return {r.id[1]: r["CA"] for r in chain if r.id[0] == " " and "CA" in r}


def strip_het(model) -> None:
    for ch in model:
        for rid in [r.id for r in ch if r.id[0] != " "]:
            ch.detach_child(rid)


def name_subsite(shell: set) -> str:
    """Label a copy by which reference sub-site its shell best matches."""
    best, best_j = None, -1.0
    for name, ref in SUBSITE_NAMES.items():
        j = len(shell & ref) / max(1, len(shell | ref))
        if j > best_j:
            best, best_j = name, j
    return best


def reference_copies(ref_path: Path, ligcode: str, chain: str = "A"):
    """The ligand copies on one reference chain, with their contact shells."""
    model = next(iter(PDBParser(QUIET=True).get_structure("ref", str(ref_path))))
    ca = [(ch.id, r.id[1], r["CA"].coord)
          for ch in model for r in ch if r.id[0] == " " and "CA" in r]
    tree = cKDTree(np.array([c[2] for c in ca]))

    copies = []
    for ch in model:
        if ch.id != chain:
            continue
        for r in ch:
            if r.resname.strip() != ligcode:
                continue
            xyz = np.array([a.coord for a in r if a.element != "H"], dtype=float)
            idx = sorted(set(sum(tree.query_ball_point(xyz, 6.0), [])))
            shell_same = {ca[i][1] for i in idx if ca[i][0] == chain}
            shell_chains = sorted({ca[i][0] for i in idx})
            copies.append({
                "resid": r.id[1],
                "n_atoms": int(len(xyz)),
                "xyz": xyz,
                "shell": sorted(shell_same),
                "touches_chains": shell_chains,
                "subsite": name_subsite(shell_same),
            })
    copies.sort(key=lambda c: c["subsite"])
    return model, ca_map(model[chain]), copies


def analyse(model, pid: str, ref_ca: dict, copies: list) -> dict:
    chains = pcna_chains(model)
    if not chains:
        return {"pdb_id": pid, "error": "no PCNA-length chain"}

    # what sits near each sub-site before we strip heteroatoms
    het = []
    for ch in model:
        for r in ch:
            if r.id[0] != " " and r.resname.strip() not in SOLVENT:
                x = np.array([a.coord for a in r if a.element != "H"], dtype=float)
                if len(x) >= 6:
                    het.append((r.resname.strip(), x))

    strip_het(model)
    out = {"pdb_id": pid, "pcna_chains": chains, "chains": {}}

    for cid in chains:
        mob = ca_map(model[cid])
        common = sorted((set(mob) & set(ref_ca)) - IDCL)
        if len(common) < MIN_ALIGN_CA:
            out["chains"][cid] = {"error": f"only {len(common)} common CA"}
            continue
        sup = Superimposer()
        sup.set_atoms([mob[i] for i in common], [ref_ca[i] for i in common])
        if sup.rms > MAX_ALIGN_RMSD:
            out["chains"][cid] = {"error": f"align rmsd {sup.rms:.2f} A",
                                  "align_rmsd_A": round(float(sup.rms), 3)}
            continue
        rot, tran = sup.rotran

        prot_all = np.array([a.coord for a in model.get_atoms()
                             if a.element != "H"], dtype=float)
        prot_pcna = np.array([a.coord for c in chains
                              for a in model[c].get_atoms()
                              if a.element != "H"], dtype=float)
        t_all, t_pcna = cKDTree(prot_all), cKDTree(prot_pcna)

        rec = {"align_rmsd_A": round(float(sup.rms), 3),
               "n_align_ca": len(common), "subsites": {}}
        for cp in copies:
            here = cp["xyz"] @ rot + tran
            d_p = t_pcna.query(here, workers=-1)[0]
            d_a = t_all.query(here, workers=-1)[0]
            occupant = None
            tz = cKDTree(here)
            for name, hx in het:
                if tz.query(hx, workers=-1)[0].min() <= 2.5:
                    occupant = name
                    break
            rec["subsites"][cp["subsite"]] = {
                "fit_fraction": round(float((d_p >= CLASH).mean()), 3),
                "min_clearance_A": round(float(d_p.min()), 2),
                "mean_clearance_A": round(float(d_p.mean()), 2),
                "n_clash": int((d_p < CLASH).sum()),
                "n_ligand_atoms": int(len(d_p)),
                "fit_fraction_with_partners": round(float((d_a >= CLASH).mean()), 3),
                "partner_occlusion": round(float((d_p >= CLASH).mean()
                                                 - (d_a >= CLASH).mean()), 3),
                "occupied_by": occupant,
            }
        rec["fit_fraction_mean"] = round(
            float(np.mean([s["fit_fraction"] for s in rec["subsites"].values()])), 3)
        out["chains"][cid] = rec
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-dir", default="data/raw")
    ap.add_argument("--ref", default="data/raw/8GLA.pdb")
    ap.add_argument("--ref-ligand", default="ZQZ")
    ap.add_argument("--ref-chain", default="A")
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args()

    ref_model, ref_ca, copies = reference_copies(
        Path(args.ref), args.ref_ligand, args.ref_chain)
    if not copies:
        print(f"FATAL: no {args.ref_ligand} on chain {args.ref_chain} of {args.ref}",
              file=sys.stderr)
        return 2

    union = set().union(*[set(c["shell"]) for c in copies])
    print(f"reference {args.ref_ligand}: {len(copies)} copies on chain "
          f"{args.ref_chain}", flush=True)
    for c in copies:
        print(f"  {c['subsite']:10} resid {c['resid']}  {c['n_atoms']} atoms  "
              f"touches {c['touches_chains']}  shell {c['shell']}")
    print(f"  union of shells == AOH_GT: {union == AOH_GT} "
          f"({len(union & AOH_GT)}/24 shared)\n", flush=True)

    raw = Path(args.raw_dir)
    ids = sorted(p.stem.upper() for p in raw.glob("*.pdb"))
    if args.only:
        want = {x.upper() for x in args.only}
        ids = [i for i in ids if i in want]

    results, failures = {}, {}
    for n, pid in enumerate(ids, 1):
        try:
            model = next(iter(PDBParser(QUIET=True).get_structure(
                pid, str(raw / f"{pid}.pdb"))))
            results[pid] = analyse(model, pid, ref_ca, copies)
        except Exception as exc:
            failures[pid] = f"{type(exc).__name__}: {exc}"
        if n % 20 == 0 or n == len(ids):
            print(f"[{n}/{len(ids)}] {pid}", flush=True)

    payload = {
        "method": "CA superposition onto reference chain, each ligand copy "
                  "carried into frame, heteroatoms stripped, heavy-atom "
                  "clearance measured per sub-site",
        "reference": {"pdb": Path(args.ref).stem.upper(),
                      "ligand": args.ref_ligand, "chain": args.ref_chain},
        "reference_copies": [{k: v for k, v in c.items() if k != "xyz"}
                             for c in copies],
        "union_shell_equals_AOH_GT": union == AOH_GT,
        "params": {"clash_A": CLASH, "align_excludes": "IDCL 118-135",
                   "min_align_ca": MIN_ALIGN_CA,
                   "max_align_rmsd_A": MAX_ALIGN_RMSD},
        "n_structures": len(results), "structures": results, "failures": failures,
    }
    Path(args.out).write_text(json.dumps(payload, indent=1), encoding="utf-8")
    print(f"wrote {args.out}  ({len(results)} ok, {len(failures)} failed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
