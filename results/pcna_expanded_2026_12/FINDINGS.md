# Expanded PCNA crawl and re-scoring — findings

**Run date:** 2026-12-13 · **Machine:** CPU only (no CUDA) · **Repo:** `C:\GNN` @ `b73878e`
**Checkpoints:** the three frozen seeds `artifacts/go_prep/seed_{42,43,44}/best.ckpt`, recorded
sha256 verified against each `best_meta.json`
**Extraction:** the frozen policy `independent_mcc_rank_fraction_size_weighted_cluster`, imported
unchanged from `scripts/independent_extraction_gate.py`

Nothing here was trained, retuned or refrozen. No MD was run and Gate 6 is untouched.

---

## 0. Verification before anything else

The per-structure wrapper was run against the committed 1W60 score CSVs
(`artifacts/go_prep/seed_stability_scores/`) and reproduces the recorded frozen result
exactly:

| | wrapper | recorded |
|---|---|---|
| CORE 3/3 | A:25,26,38,39,40,41,42,44,45,46,47 | identical |
| SUPPORTED ≥2/3 | +A:27,43,232,233,234 | identical |
| mean literal pairwise Jaccard | 0.6792 | 0.6792 |
| minimum pairwise Jaccard | 0.6316 | 0.6316 |

So the 104-structure numbers below are on the same footing as the frozen candidate.

---

## 1. What the crawl found

| | count |
|---|---:|
| human PCNA in RCSB today (UniProt **P12004**) | **104** |
| ≥30 % sequence identity to human PCNA (incl. yeast/archaeal clamps) | 188 |
| previously scored by this project | 59 |
| **new human PCNA structures** | **45** |
| fetched successfully | 104 (2 unusable: `8UI7` served an empty file, `8UMW` will not convert to legacy PDB) |

Four entries — `1U7B`, `3VKX`, `7EFA`, `9N3L` — contain a single PCNA chain. A two-subunit
interface pocket cannot exist in them, so an absent cluster there carries no information.
They are flagged in the crawl manifest rather than silently scored.

---

## 2. A bug this run exposed, and the fix

`scripts/independent_extraction_gate.py` ranks DBSCAN clusters **globally over every chain in
the deposited file.** It has no "is this chain PCNA?" guard, because it was only ever run on
1W60, where every chain is PCNA. `scripts/run_v3_inference.py` does have one (keep chains of
200–300 aa).

Over 104 structures, 40-odd of which are large multi-protein complexes, the omission bites. On
the five polymerase-delta holoenzyme entries — `6S1M`, `6S1N`, `6S1O`, `6TNY`, `6TNZ` — the
top-ranked cluster landed **entirely on chain B, the 431-residue POLD2 subunit**, while PCNA was
chains E/F/G. The "pocket" was on a different protein.

This is the same defect class as the 9B8T chain-assignment error and the 1AXC/5E0V apo
mix-ups: the pipeline does not check that the thing it is measuring is the thing it means.

**Fix:** `scripts/extract_pcna_expanded.py --restrict-pcna-chains` applies the same
200–300 aa chain mask before clustering. It is a **no-op on 1W60** (both deposited chains are
255 aa) and the frozen result reproduces bit-for-bit under it, so it is a strictly safe
restriction. Off-PCNA pockets go from 5 to 0. All numbers below use it;
`extraction_results_unrestricted.json` keeps the unrestricted run for comparison.

---

## 3. The main result: the candidate is the known pocket, in almost every structure

| | |
|---|---:|
| structures clearing the frozen pre-MD go-gate | **55 / 104** (previously: 1W60 alone) |
| recovering ≥5 of the 24 AOH1996 ground-truth residues | 98 / 104 |
| recovering ≥15 | 35 / 104 |
| recovering ≥20 | 10 / 104 |
| meeting the **strong** robustness target (mean J ≥ 0.75 **and** min ≥ 0.65) | **20 / 104** |

1W60 itself does **not** meet the strong target (0.6792 / 0.6316) — that is active blocker #1 in
`PROJECT_STATE.md`. Twenty other PCNA conformers do, several with much higher AOH recovery:

| PDB | mean J | min J | core 3/3 | AOH | res (Å) | what it is |
|---|---:|---:|---:|---:|---:|---|
| 9O6R | 0.885 | 0.870 | 20 | 20/24 | 2.87 | caPCNA + AOH2.29-LE co-crystal |
| 8YJW | 0.889 | 0.875 | 21 | 20/24 | 3.55 | PCNA–FEN1, state H |
| 8GLA | 0.873 | 0.846 | 22 | 20/24 | 3.77 | caPCNA + AOH1996-1LE (in fine-tuning) |
| 8GL9 | 0.861 | 0.833 | 20 | 20/24 | 2.81 | caPCNA + AOH1160-1LE (in fine-tuning) |
| 9CG4 | 0.849 | 0.826 | 18 | 19/24 | 3.37 | FAN1–PCNA–DNA |
| 6EHT | 0.848 | 0.818 | 18 | 17/24 | 3.20 | PCNA + p15PAF |
| 8YJH | 0.840 | 0.833 | 20 | 20/24 | 3.68 | PCNA–FEN1, state A |
| 8YJQ | 0.766 | 0.724 | 20 | **23/24** | 3.51 | PCNA–FEN1, state C |
| 1W60 | 0.679 | 0.632 | 11 | 15/24 | 3.15 | **the frozen candidate's source — fails** |

Read this carefully, because it cuts both ways:

- It is **not** a new pocket. The consensus pocket in essentially every structure is the
  AOH1996 site. The most frequent residue outside the recorded 24-residue ground truth is
  **43** (in 90 of 104 structures), which is immediately adjacent to the 38–47 block, followed
  by 235 (39 structures), adjacent to 231–234. These are fringe extensions of the known site,
  not a second site. **The network found no novel pocket on PCNA.**
- It **is** a better-behaved version of the project's own candidate. The frozen candidate was
  derived from the one structure in the set where the three seeds agree least.

---

## 4. A structure the project does not know about: 9O6R

`9O6R` — *"Co-crystal structure of caPCNA bound to the AOH1996 derivative, AOH2.29-LE"*,
ligand code **XEU**, X-ray, **2.87 Å**, released **2026-07-15**.

Why it matters:

1. **It is an independent AOH-site ground truth.** It is absent from every split file and from
   the 59-structure set, so unlike 8GLA and 8GL9 it is not contaminated by PCNA fine-tuning.
2. **It passes the project's own resolution filter.** 8GLA is 3.77 Å and only enters via the
   `PCNA_CORE_IDS` allowlist that bypasses the 3.5 Å cut. 9O6R needs no exception, and is a
   full angstrom better.
3. **It independently confirms the ground-truth residue list, and adds residue 43.** The Cα-within-6 Å
   contact shells, derived here from the deposited coordinates:

   | structure | ligand | shell | vs recorded 24-residue AOH_GT |
   |---|---|---:|---|
   | 8GLA | ZQZ (AOH1996-1LE) | 25 residues, chains A+B | all 24, plus residue **23** |
   | 9O6R | XEU (AOH2.29-LE) | 25 residues, chains A+B | all 24, plus residue **43** |

   A different ligand, a different crystal, better resolution — same site. And the extra residue
   it adds, **43**, is exactly the residue the frozen 1W60 candidate put in its SUPPORTED tier
   and the one the model flags most often across the whole set. That is one small thing the
   model got right that can now be checked against an experiment rather than against itself.

**Suggested use:** 9O6R is the better positive control for the MD package than 8GLA, on
resolution alone, and it is a second control rather than a replacement — the v2 harness's
positive-control gate gets stronger with two.

---

## 5. The question this run was really for: does the score move across conformers?

The model reads one static structure, so the deposited PDB is the only ensemble it has ever
been shown. Across all 104 conformers — apo, p21-bound, FEN1-bound, polymerase-bound,
clamp-loader-bound, and three AOH co-crystals — the mean score over the 24 AOH residues:

| quantity | across 104 structures |
|---|---|
| AOH-site mean score | min 0.465 · median 0.530 · max 0.592 · **sd 0.030** |
| whole-PCNA background | min 0.274 · median 0.298 · max 0.337 · sd 0.016 |
| AOH − background contrast | min 0.168 · median 0.220 · max 0.284 · sd 0.021 — **positive in 104/104** |

**The answer is no.** Coefficient of variation at the AOH site is **5.8 %**. The signal is
essentially constant across every conformational state PCNA has been crystallised or imaged in.

That settles the scaling question directly: **adding PCNA structures cannot produce information
about pocket opening.** The model is reading sequence and fold, not conformation — which is
what section 4.3 of `LITERATURE_REVIEW_AND_POCKET_GAP_2026-08-26.md` predicted from the
architecture, now measured on 104 structures instead of argued from the loss function. The
consistently positive contrast is the same foreground-versus-background quantity as the
recorded `disc_score`, not an apo↔holo discriminator.

**One flag, explicitly not a finding.** At the AOH residues, the three co-crystals score
8GLA 0.592, 8GL9 0.563, **9O6R 0.557**, against apo 1W60 0.494 and p21-bound 1AXC 0.484. The
uncontaminated one, 9O6R, sits **+0.063 above apo**. The earlier measurement of holo − apo at
matched residues was ≈ −0.04. This is a different protocol (three frozen seeds, chain-restricted)
and a different structure, and it is n = 1 against n = 1 across different crystal forms,
resolutions and methods — so it is a reason to run the comparison properly, not a result. Only
three structures in the whole PDB have a ligand at this site, two of them in fine-tuning, so a
properly powered apo-versus-holo test is not available from crystallography at all. It needs MD.

---

## 6. Housekeeping

- Three-seed scoring of 104 structures took **898 s on CPU**. No GPU is needed for this path,
  so it can be re-run any time the PDB grows.
- Chain symmetry is a smaller effect than expected. Comparing chain-aware with chain-blind
  (residue-number-only) seed agreement: mean 0.486 → 0.549, and the count meeting the strong
  target is **20 either way**. Ten structures are materially affected (same site, different copy
  of the ring: `5MOM`, `2ZVK`, `8B8T`, `9GY0`, `9B8T`, `8YJZ`, `6S1M`, `8UMW`, `8E84`, `9NEA`).
  So seed disagreement is mostly real boundary disagreement, not a symmetry artifact.
- Ring completeness does **not** explain seed agreement. Grouped by number of PCNA-length chains
  in the deposited file, mean literal Jaccard is 0.389 (1 chain), 0.521 (2), 0.474 (3), 0.595 (4),
  0.559 (6) — no monotonic trend. A plausible hypothesis, checked and dropped.
- The frozen seed checkpoints' training lineage relative to the virtual-node batch-mixing fix
  (commit `84c6aaa`) is **still unresolved**. Their mtime postdates it; mtime is not provenance.
  Recorded in `scoring_manifest.json` as a caveat rather than asserted either way.

## 7. Files

| path | what |
|---|---|
| `data/raw_intake/pcna_expanded_2026_12/pcna_expanded_manifest.json` | discovery + fetch provenance, per structure |
| `results/pcna_expanded_2026_12/scoring_manifest.json` | checkpoint and ESM provenance, per-seed score stats |
| `results/pcna_expanded_2026_12/extraction_results.json` | frozen policy, PCNA chains only (primary) |
| `results/pcna_expanded_2026_12/extraction_results_unrestricted.json` | frozen policy as literally implemented |
| `results/pcna_expanded_2026_12/expanded_summary.csv` | flat table, one row per structure |
| `results/pcna_expanded_2026_12/EXPANDED_PCNA_REPORT.md` | generated tables |
| `scripts/pcna_expanded_crawl.py` · `score_pcna_expanded.py` · `extract_pcna_expanded.py` · `report_pcna_expanded.py` | the pipeline |

Fetched structure files (`data/raw/`, `data/processed/`) and ESM2 caches
(`data/esm_features_expanded/`) are untracked and not committed — `C:\GNN` is
`Reshwant-Borra/GNN_PCNA`, so what to track there is a co-author call.
