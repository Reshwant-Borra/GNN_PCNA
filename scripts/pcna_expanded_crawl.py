"""Expanded PCNA structure crawl (2026-12).

Discovers every PCNA structure currently in the RCSB PDB, fetches it, converts it
to the format the existing GNN inference path expects, and records provenance for
each one so a downstream score can be traced back to a file and a query.

Two discovery tiers, kept separate on purpose:

  tier1_human  UniProt accession exact match on P12004 (human PCNA).
               These are the structures the project's claims are about.
  tier2_homolog >=30% sequence identity to the human PCNA sequence. Yeast,
               archaeal and viral sliding clamps. Useful as out-of-distribution
               context, NOT as evidence about human PCNA.

What it deliberately does NOT do
--------------------------------
* It does not reconstruct biological assemblies. The AOH1996 pocket only exists
  at a two-subunit interface, so a deposited asymmetric unit that does not
  contain the ring cannot show it. This script RECORDS the chain inventory and
  flags such entries (`assembly_warning`) instead of silently scoring them --
  the class of bug that produced the wrong-chain 9B8T and 1AXC results.
* It does not score anything. Discovery and fetch only.

Usage
-----
    python scripts/pcna_expanded_crawl.py --tier1              # 104 human
    python scripts/pcna_expanded_crawl.py --tier1 --tier2      # + homologs
    python scripts/pcna_expanded_crawl.py --tier1 --discover-only
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

RAW_DIR = REPO / "data" / "raw"
PROC_DIR = REPO / "data" / "processed"
OUT_DIR = REPO / "data" / "raw_intake" / "pcna_expanded_2026_12"

SEARCH_URL = "https://search.rcsb.org/rcsbsearch/v2/query"
ENTRY_URL = "https://data.rcsb.org/rest/v1/core/entry/{}"
PDB_URL = "https://files.rcsb.org/download/{}.pdb"
CIF_URL = "https://files.rcsb.org/download/{}.cif"

HEADERS = {"User-Agent": "pcna-structure-survey/1.0"}
TIMEOUT = 60
RETRIES = 3

HUMAN_PCNA_ACCESSION = "P12004"

# UniProt P12004 canonical sequence (human PCNA, 261 aa).
PCNA_HUMAN_SEQ = (
    "MFEARLVQGSILKKVLEALKDLINEACWDISSSGVNLQSMDSSHVSLVQLTLRSEGFDTYRCDRNLAMGVNLTSMSKILKCAG"
    "NEDIITLRAEDNADTLALVFEAPNQEKVSDYEMKLMDLDVEQLGIPEQEYSCVVKMPSGEFARICRDLSHIGDAVVISCAKDG"
    "VKFSASGELGNGNIKLSQTSNVDKEEEAVTIEMNEPVQLTFALRYLNFFTKATPLSSTVTLSMSADVPLVVEYKIADMGHLKY"
    "YLAPKIEDEEGS"
)

# Entries carrying a standing scientific caveat. Recorded, not excluded.
KNOWN_FLAGS = {
    "8GLA": ("POSITIVE_CONTROL",
             "AOH1996/ZQZ bound at the A-B interface; 3.77 A, above the 3.5 A filter; "
             "in PCNA fine-tuning, so not independent (PMID 37531956)"),
    "5E0V": ("VARIANT_NOT_APO",
             "PCNA S228I disease variant + FEN1 peptide; not apo WT (PMID 26688547)"),
    "1AXC": ("NOT_APO",
             "PCNA-p21 peptide complex; not apo. True apo reference is 1W60"),
    "9B8T": ("CHAIN_ASSIGNMENT_HAZARD",
             "chain A is DNA pol epsilon; PCNA is chains B/C/D"),
    "1W60": ("APO_REFERENCE", "native human PCNA; the project's apo reference"),
}


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _post(payload: dict) -> dict | None:
    for attempt in range(RETRIES):
        try:
            r = requests.post(SEARCH_URL, json=payload, headers=HEADERS, timeout=TIMEOUT)
            if r.status_code == 204:
                return None
            r.raise_for_status()
            return r.json()
        except requests.RequestException as exc:
            if attempt == RETRIES - 1:
                raise
            print(f"    retry {attempt + 1}/{RETRIES} after {type(exc).__name__}")
            time.sleep(2.0 * (attempt + 1))
    return None


def _request_options(rows: int = 2000) -> dict:
    return {
        "return_type": "entry",
        "request_options": {
            "paginate": {"start": 0, "rows": rows},
            "results_content_type": ["experimental"],
        },
    }


def discover_tier1() -> tuple[list[str], dict]:
    """Human PCNA by UniProt accession."""
    payload = {
        "query": {
            "type": "terminal",
            "service": "text",
            "parameters": {
                "attribute": "rcsb_polymer_entity_container_identifiers."
                             "reference_sequence_identifiers.database_accession",
                "operator": "exact_match",
                "value": HUMAN_PCNA_ACCESSION,
            },
        }
    }
    payload.update(_request_options())
    data = _post(payload)
    ids = [h["identifier"] for h in (data or {}).get("result_set", [])]
    return ids, {"query_payload": payload, "total_count": (data or {}).get("total_count", 0),
                 "queried_at": utcnow()}


def discover_tier2() -> tuple[list[str], dict]:
    """Sliding-clamp homologs by sequence similarity to human PCNA."""
    payload = {
        "query": {
            "type": "terminal",
            "service": "sequence",
            "parameters": {
                "evalue_cutoff": 0.1,
                "identity_cutoff": 0.3,
                "sequence_type": "protein",
                "value": PCNA_HUMAN_SEQ,
            },
        }
    }
    payload.update(_request_options())
    data = _post(payload)
    ids = [h["identifier"] for h in (data or {}).get("result_set", [])]
    return ids, {"query_payload": payload, "total_count": (data or {}).get("total_count", 0),
                 "queried_at": utcnow()}


def fetch_entry_metadata(pdb_id: str) -> dict:
    for attempt in range(RETRIES):
        try:
            r = requests.get(ENTRY_URL.format(pdb_id), headers=HEADERS, timeout=TIMEOUT)
            r.raise_for_status()
            d = r.json()
            break
        except requests.RequestException:
            if attempt == RETRIES - 1:
                return {"metadata_error": "unavailable"}
            time.sleep(2.0 * (attempt + 1))
    else:  # pragma: no cover
        return {"metadata_error": "unavailable"}

    entry_info = d.get("rcsb_entry_info", {}) or {}
    res = entry_info.get("resolution_combined") or []
    return {
        "title": (d.get("struct", {}) or {}).get("title"),
        "method": entry_info.get("experimental_method"),
        "resolution_angstrom": res[0] if res else None,
        "deposited_polymer_entity_count": entry_info.get("deposited_polymer_entity_count"),
        "deposited_model_count": entry_info.get("deposited_model_count"),
        "nonpolymer_entity_ids": (d.get("rcsb_entry_container_identifiers", {}) or {})
                                 .get("non_polymer_entity_ids") or [],
        "release_date": (d.get("rcsb_accession_info", {}) or {}).get("initial_release_date"),
    }


def download_structure(pdb_id: str) -> dict:
    """Fetch legacy PDB if it exists, else mmCIF converted with gemmi.

    Returns a record describing which route was used; large / modern entries have
    no legacy PDB file at all, and silently skipping them would bias the survey
    toward old structures.
    """
    dest = RAW_DIR / f"{pdb_id}.pdb"
    if dest.exists():
        return {"source_format": "cached", "raw_path": str(dest.relative_to(REPO)),
                "raw_sha256": sha256_file(dest)}

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    try:
        r = requests.get(PDB_URL.format(pdb_id), headers=HEADERS, timeout=TIMEOUT)
        if r.status_code == 200 and r.content.startswith((b"HEADER", b"ATOM", b"REMARK", b"CRYST")):
            dest.write_bytes(r.content)
            return {"source_format": "pdb", "raw_path": str(dest.relative_to(REPO)),
                    "raw_sha256": sha256_file(dest)}
    except requests.RequestException as exc:
        print(f"    {pdb_id}: pdb route failed ({type(exc).__name__}), trying mmCIF")

    try:
        import gemmi
    except ImportError:
        return {"fetch_error": "no legacy PDB and gemmi not installed"}

    cif_dir = OUT_DIR / "mmcif"
    cif_dir.mkdir(parents=True, exist_ok=True)
    cif_path = cif_dir / f"{pdb_id}.cif"
    try:
        r = requests.get(CIF_URL.format(pdb_id), headers=HEADERS, timeout=TIMEOUT)
        r.raise_for_status()
        cif_path.write_bytes(r.content)
    except requests.RequestException as exc:
        return {"fetch_error": f"mmCIF fetch failed: {type(exc).__name__}"}

    try:
        st = gemmi.read_structure(str(cif_path))
        st.setup_entities()
        # Long chain names and >62k atoms cannot be written as legacy PDB.
        st.shorten_chain_names()
        st.write_pdb(str(dest))
    except Exception as exc:  # gemmi raises bare RuntimeError for unwritable models
        return {"fetch_error": f"mmCIF->PDB conversion failed: {exc}",
                "cif_path": str(cif_path.relative_to(REPO))}

    return {"source_format": "mmcif_converted", "raw_path": str(dest.relative_to(REPO)),
            "raw_sha256": sha256_file(dest), "cif_path": str(cif_path.relative_to(REPO))}


def inventory_chains(pdb_id: str) -> dict:
    """Count amino-acid residues per chain and flag assemblies that cannot show
    an interface pocket."""
    from src.data_processing.fetch_structures import strip_processed
    from src.data_processing.parse_pdb import parse_pdb

    PROC_DIR.mkdir(parents=True, exist_ok=True)
    clean = strip_processed(pdb_id)
    if clean is None:
        return {"clean_error": "raw pdb missing"}

    try:
        residues = parse_pdb(clean)
    except Exception as exc:
        return {"clean_error": f"parse failed: {exc}",
                "clean_path": str(clean.relative_to(REPO))}

    sizes: dict[str, int] = {}
    for r in residues:
        sizes[r.chain] = sizes.get(r.chain, 0) + 1

    # Same heuristic run_v3_inference.py uses to decide which chains are PCNA.
    pcna_chains = sorted(c for c, n in sizes.items() if 200 <= n <= 300)

    warning = None
    if len(pcna_chains) == 0:
        warning = "no chain of PCNA length (200-300 aa); inference will fall back to all chains"
    elif len(pcna_chains) == 1:
        warning = ("single PCNA chain in the deposited file: a two-subunit interface pocket "
                   "such as the AOH1996 site cannot exist here")
    elif len(pcna_chains) == 2:
        warning = ("two PCNA chains: one ring interface present, ring incomplete; "
                   "interface results are interpretable, ring-wide ones are not")

    return {
        "clean_path": str(clean.relative_to(REPO)),
        "n_residues": len(residues),
        "chain_sizes": sizes,
        "pcna_length_chains": pcna_chains,
        "n_pcna_length_chains": len(pcna_chains),
        "assembly_warning": warning,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tier1", action="store_true", help="human PCNA (UniProt P12004)")
    ap.add_argument("--tier2", action="store_true", help="homologs at >=30%% sequence identity")
    ap.add_argument("--discover-only", action="store_true",
                    help="run the queries and write the manifest, download nothing")
    ap.add_argument("--limit", type=int, default=None, help="cap the number fetched (debugging)")
    args = ap.parse_args()

    if not (args.tier1 or args.tier2):
        ap.error("pick at least one of --tier1 / --tier2")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest: dict = {
        "created_at": utcnow(),
        "purpose": "expanded PCNA structure survey for GNN re-scoring",
        "scoring_status": "NOT_SCORED -- discovery and fetch only",
        "tiers": {},
        "structures": {},
    }

    ids: list[tuple[str, str]] = []
    if args.tier1:
        print("Discovering tier 1 (human PCNA, UniProt P12004) ...")
        t1, meta1 = discover_tier1()
        manifest["tiers"]["tier1_human"] = {**meta1, "n_ids": len(t1), "ids": t1}
        print(f"  {len(t1)} entries")
        ids += [(i, "tier1_human") for i in t1]
    if args.tier2:
        print("Discovering tier 2 (homologs >=30% identity) ...")
        t2, meta2 = discover_tier2()
        seen = {i for i, _ in ids}
        t2_only = [i for i in t2 if i not in seen]
        manifest["tiers"]["tier2_homolog"] = {**meta2, "n_ids": len(t2),
                                              "n_not_in_tier1": len(t2_only), "ids": t2}
        print(f"  {len(t2)} entries, {len(t2_only)} not already in tier 1")
        ids += [(i, "tier2_homolog") for i in t2_only]

    manifest_path = OUT_DIR / "pcna_expanded_manifest.json"

    if args.discover_only:
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"\nDiscovery written to {manifest_path.relative_to(REPO)}")
        return 0

    if args.limit:
        ids = ids[: args.limit]

    print(f"\nFetching {len(ids)} structures ...")
    failures: list[str] = []
    for n, (pdb_id, tier) in enumerate(ids, 1):
        rec: dict = {"tier": tier, "fetched_at": utcnow()}
        flag = KNOWN_FLAGS.get(pdb_id)
        if flag:
            rec["flag"], rec["flag_note"] = flag

        rec.update(fetch_entry_metadata(pdb_id))
        rec.update(download_structure(pdb_id))
        if "fetch_error" not in rec:
            rec.update(inventory_chains(pdb_id))

        bad = rec.get("fetch_error") or rec.get("clean_error")
        if bad:
            failures.append(f"{pdb_id}: {bad}")
            status = f"FAIL ({bad[:60]})"
        else:
            status = (f"{rec.get('n_residues', '?')} res, "
                      f"{rec.get('n_pcna_length_chains', '?')} PCNA chains")
            if rec.get("assembly_warning"):
                status += "  [warn]"
        print(f"  [{n:>3}/{len(ids)}] {pdb_id}  {status}")

        manifest["structures"][pdb_id] = rec
        if n % 20 == 0:
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    manifest["n_structures"] = len(manifest["structures"])
    manifest["n_failures"] = len(failures)
    manifest["failures"] = failures
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print(f"\nDone. {len(manifest['structures']) - len(failures)} usable, "
          f"{len(failures)} failed.")
    print(f"Manifest: {manifest_path.relative_to(REPO)}")
    if failures:
        print("Failures:")
        for f in failures:
            print(f"  {f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
