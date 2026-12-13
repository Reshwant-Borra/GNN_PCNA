"""Prepare coordinates for the structural paper figures.

Builds the biological PCNA homotrimers for 1W60 (apo) and 8GLA (AOH1996-1LE-bound),
superposes everything into one canonical frame, and extracts aligned snapshots from
the exploratory 1AXC MD run. Rendering lives in render_figures.py.

Canonical frame: ring centre at the origin, ring axis = +z pointing out of the FRONT face
(the face carrying the IDCL and C-termini), and the chain-A candidate site on +y.
A PyMOL camera with an identity rotation therefore looks straight at the front face.

Run with any Python that has gemmi + mdtraj + numpy:
    python paper/structural_figures/prep_structures.py
"""
from __future__ import annotations

import itertools
import json
import urllib.request
from pathlib import Path

import gemmi
import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
CACHE = HERE / "_cache"
PREP = HERE / "_prepared"

CONSENSUS_JSON = REPO / "md_validation_4070/pockets/final_consensus_1w60_20260815.json"
AOH_JSON = REPO / "md_validation_4070/pockets/aoh1996.json"
MD_ROOT = REPO / "outputs/phase5_md/time_crunch_1axc_25ns"
MD_REP = MD_ROOT / "replicate_01"
NS_PER_FRAME = 0.1  # analysis_fixed/analysis_summary.json
SNAPSHOT_NS = (0.0, 10.0, 20.0)
# windows analysed by scripts/phase5_analyze_1axc_md_fixed.py (excluded from the alignment core)
MD_WINDOWS = [(239, 243), (28, 32), (206, 210), (134, 138), (118, 122)]

LIGAND = "ZQZ"  # AOH1996-1LE in 8GLA
DROP_RESN = {"HOH", "CL", "NA", "SO4", "GOL", "EDO"}


def fetch_cif(pdb_id: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    out = CACHE / f"{pdb_id.lower()}.cif"
    if not out.exists():
        url = f"https://files.rcsb.org/download/{pdb_id.upper()}.cif"
        print(f"[fetch] {url}")
        urllib.request.urlretrieve(url, out)
    return out


def build_trimer(pdb_id: str, keep_ligand: bool) -> gemmi.Structure:
    """Biological assembly 1 -> clean structure with PCNA chains renamed A, B, C."""
    st = gemmi.read_structure(str(fetch_cif(pdb_id)))
    st.setup_entities()
    model = gemmi.make_assembly(st.assemblies[0], st[0], gemmi.HowToNameCopiedChain.AddNumber)
    clean = gemmi.Structure()
    clean.cell = gemmi.UnitCell()  # drop the crystal cell: no symmetry mates downstream
    nm = gemmi.Model("1")
    letters = iter("ABC")
    for ch in model:
        poly = ch.get_polymer()
        if not poly or len(poly) < 200:
            continue
        nc = gemmi.Chain(next(letters))
        for res in ch:
            if res.name in DROP_RESN:
                continue
            if res.het_flag == "H" and not (keep_ligand and res.name == LIGAND):
                continue
            nc.add_residue(res)
        nm.add_chain(nc)
    if len(nm) != 3:
        raise SystemExit(f"{pdb_id}: expected 3 PCNA chains in assembly 1, got {len(nm)}")
    clean.add_model(nm)
    clean.setup_entities()
    return clean


def ca_map(st: gemmi.Structure) -> dict[tuple[str, int], np.ndarray]:
    out = {}
    for ch in st[0]:
        for res in ch:
            a = res.find_atom("CA", "*")
            if a and res.het_flag != "H":
                out[(ch.name, res.seqid.num)] = np.array(a.pos.tolist())
    return out


def kabsch(P: np.ndarray, Q: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """R, t minimising |P @ R.T + t - Q|; returns rmsd too."""
    pc, qc = P.mean(0), Q.mean(0)
    U, _, Vt = np.linalg.svd((P - pc).T @ (Q - qc))
    d = np.sign(np.linalg.det(U @ Vt))
    R = (U @ np.diag([1, 1, d]) @ Vt).T
    t = qc - pc @ R.T
    rmsd = float(np.sqrt((((P @ R.T + t) - Q) ** 2).sum(1).mean()))
    return R, t, rmsd


def transform(st: gemmi.Structure, R: np.ndarray, t: np.ndarray) -> None:
    for ch in st[0]:
        for res in ch:
            for a in res:
                p = np.array(a.pos.tolist()) @ R.T + t
                a.pos = gemmi.Position(*p)


def canonical_frame(st: gemmi.Structure, site_resids: list[int]) -> tuple[np.ndarray, np.ndarray]:
    """Rotation/translation taking the trimer into the canonical front-face frame."""
    cas = ca_map(st)
    allca = np.array(list(cas.values()))
    centre = allca.mean(0)
    cents = np.array([np.mean([v for (c, _), v in cas.items() if c == ch], 0) for ch in "ABC"])
    _, _, Vt = np.linalg.svd(cents - cents.mean(0))
    z = Vt[2]
    front = np.array([v for (c, r), v in cas.items() if 118 <= r <= 135 or r >= 250]).mean(0)
    if np.dot(front - centre, z) < 0:
        z = -z
    site = np.array([cas[("A", r)] for r in site_resids if ("A", r) in cas]).mean(0) - centre
    y = site - np.dot(site, z) * z
    y /= np.linalg.norm(y)
    x = np.cross(y, z)
    R = np.vstack([x, y, z])  # rows = new axes
    return R, -centre @ R.T


def write(st: gemmi.Structure, name: str) -> Path:
    PREP.mkdir(parents=True, exist_ok=True)
    path = PREP / name
    st.write_pdb(str(path), gemmi.PdbWriteOptions(minimal=True))
    return path


def prep_crystal(meta: dict) -> tuple[gemmi.Structure, gemmi.Structure]:
    cons = json.loads(CONSENSUS_JSON.read_text())
    site = [r["resid"] for r in cons["core_3of3"]]

    apo = build_trimer("1W60", keep_ligand=False)
    R, t = canonical_frame(apo, site)
    transform(apo, R, t)

    holo = build_trimer("8GLA", keep_ligand=True)
    a, h = ca_map(apo), ca_map(holo)
    common = sorted(set(a) & set(h))
    Rh, th, rmsd = kabsch(np.array([h[k] for k in common]), np.array([a[k] for k in common]))
    transform(holo, Rh, th)
    meta["8GLA_on_1W60_trimer_CA_rmsd_A"] = round(rmsd, 3)
    meta["8GLA_on_1W60_trimer_CA_n"] = len(common)
    write(apo, "1w60_trimer.pdb")
    write(holo, "8gla_trimer.pdb")
    print(f"[prep] 8GLA -> 1W60 trimer CA rmsd {rmsd:.2f} A over {len(common)} CA")
    return apo, holo


def prep_md(apo: gemmi.Structure, meta: dict) -> None:
    import mdtraj as md

    top_pdb = MD_REP / "solvated_initial.pdb"
    top = md.load_topology(str(top_pdb))
    prot = top.select("protein")
    print(f"[md] loading {MD_REP / 'trajectory.dcd'} ({len(prot)} protein atoms)")
    traj = md.load_dcd(str(MD_REP / "trajectory.dcd"), top=str(top_pdb), atom_indices=prot)
    tt = traj.topology
    traj.make_molecules_whole(inplace=True)
    # Three equal-size chains defeat mdtraj's anchor heuristic; anchor all three together
    # so the ring is imaged as one unit.
    chains = [set(ch.atoms) for ch in tt.chains]
    traj.image_molecules(inplace=True, anchor_molecules=chains, other_molecules=[])

    window_res = {r.index for r in tt.residues
                  if any(s <= r.resSeq <= e for s, e in MD_WINDOWS)}
    ca = tt.select("name CA")
    core = np.array([i for i in ca if tt.atom(i).residue.index not in window_res])
    traj.superpose(traj, 0, atom_indices=core)
    rmsd_nm = md.rmsd(traj, traj, 0, atom_indices=core)

    # Map the MD chains (A, C, E in the 1AXC topology) onto the canonical 1W60 chains by
    # choosing the chain permutation with the lowest CA rmsd, then move every frame there.
    md_chains = [c for c in tt.chains]
    apo_ca = ca_map(apo)

    def ca_xyz(frame: int, chain_order: list) -> tuple[np.ndarray, np.ndarray]:
        P, Q = [], []
        for new, ch in zip("ABC", chain_order):
            for res in ch.residues:
                key = (new, res.resSeq)
                at = [a.index for a in res.atoms if a.name == "CA"]
                if at and key in apo_ca:
                    P.append(traj.xyz[frame, at[0]] * 10.0)
                    Q.append(apo_ca[key])
        return np.array(P), np.array(Q)

    best = None
    for order in itertools.permutations(md_chains):
        order = list(order)
        P, Q = ca_xyz(0, order)
        R, t, r = kabsch(P, Q)
        if best is None or r < best[3]:
            best = (order, R, t, r)
    order, R, t, r = best
    meta["md_frame0_on_1W60_trimer_CA_rmsd_A"] = round(r, 3)
    meta["md_chain_map"] = {ch.chain_id: new for new, ch in zip("ABC", order)}
    print(f"[md] frame0 -> 1W60 CA rmsd {r:.2f} A, chain map {meta['md_chain_map']}")

    rename = {ch.index: new for new, ch in zip("ABC", order)}
    for ns in SNAPSHOT_NS:
        fi = int(round(ns / NS_PER_FRAME))
        xyz = traj.xyz[fi] * 10.0 @ R.T + t
        lines = []
        for a in tt.atoms:
            if a.element is not None and a.element.symbol == "H":
                continue
            x, y, z = xyz[a.index]
            res = a.residue
            name = a.name if len(a.name) == 4 else f" {a.name:<3s}"
            lines.append(f"ATOM  {a.index % 100000:5d} {name} {res.name:>3s} "
                         f"{rename[res.chain.index]}{res.resSeq:4d}    "
                         f"{x:8.3f}{y:8.3f}{z:8.3f}  1.00  0.00          "
                         f"{a.element.symbol:>2s}")
        out = PREP / f"1axc_md_{int(ns):02d}ns.pdb"
        out.write_text("\n".join(lines) + "\nEND\n")
        meta.setdefault("md_snapshots", []).append(
            {"ns": ns, "frame": fi, "core_ca_rmsd_nm": round(float(rmsd_nm[fi]), 4),
             "file": out.name})
        print(f"[md] wrote {out.name} (frame {fi}, core-CA rmsd {rmsd_nm[fi]:.3f} nm)")


def main() -> None:
    meta: dict = {}
    apo, _ = prep_crystal(meta)
    prep_md(apo, meta)
    (PREP / "prep_meta.json").write_text(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
