# Expanded PCNA re-scoring — results

**Generated:** 2026-12-13T15:24:30.082434+00:00
**Frozen policy:** `independent_mcc_rank_fraction_size_weighted_cluster`
**Structures analysed:** 104  ·  **failed:** 0

> Candidate pockets are DBSCAN clusters over high-scoring residues, produced downstream of a per-residue classifier that was never trained to locate a pocket as an object. These are prioritized hypotheses, not detections, and nothing here speaks to whether any site opens.

## 1. Candidate pockets that clear the frozen pre-MD gate

55 of 104 structures clear it (valid cluster in all three seeds, mean pairwise Jaccard >= 0.50, >= 8 consensus residues, no non-positive runner-up margin).

| PDB | chains | core 3/3 | supported >=2/3 | mean J | min J | AOH overlap | res (A) |
|---|---|---:|---:|---:|---:|---:|---:|
| 8YJQ | A | 20 | 26 | 0.766 | 0.724 | 23/24 | 3.51 |
| 8GL9 | A | 20 | 22 | 0.861 | 0.833 | 20/24 | 2.81 |
| 8GLA | A | 22 | 24 | 0.873 | 0.846 | 20/24 | 3.77 |
| 8YJH | A | 20 | 23 | 0.840 | 0.833 | 20/24 | 3.68 |
| 8YJR | A | 19 | 22 | 0.835 | 0.800 | 20/24 | 3.51 |
| 8YJS | A | 19 | 21 | 0.835 | 0.760 | 20/24 | 3.55 |
| 8YJU | A | 19 | 22 | 0.835 | 0.800 | 20/24 | 3.78 |
| 8YJW | A | 21 | 22 | 0.889 | 0.875 | 20/24 | 3.55 |
| 9CL7 | B | 17 | 21 | 0.804 | 0.708 | 20/24 | 3.83 |
| 9O6R | A | 20 | 21 | 0.885 | 0.870 | 20/24 | 2.87 |
| 8YJV | A | 19 | 21 | 0.831 | 0.826 | 19/24 | 3.51 |
| 9CG4 | B | 18 | 20 | 0.849 | 0.826 | 19/24 | 3.37 |
| 9CHM | B | 16 | 20 | 0.766 | 0.739 | 19/24 | 3.47 |
| 9IIN | H | 18 | 20 | 0.824 | 0.783 | 19/24 | 3.20 |
| 9UIQ | H | 18 | 20 | 0.824 | 0.783 | 19/24 | 3.20 |
| 7M5N | A,B | 14 | 28 | 0.604 | 0.469 | 18/24 | 3.11 |
| 6EHT | A | 18 | 19 | 0.848 | 0.818 | 17/24 | 3.20 |
| 6GIS | A | 17 | 19 | 0.815 | 0.810 | 17/24 | 2.82 |
| 8F5Q | A | 18 | 20 | 0.848 | 0.818 | 17/24 | 1.90 |
| 8YJL | A | 18 | 19 | 0.874 | 0.818 | 17/24 | 3.51 |
| 1AXC | A | 8 | 17 | 0.580 | 0.474 | 16/24 | 2.60 |
| 1VYM | A | 12 | 17 | 0.717 | 0.667 | 16/24 | 2.30 |
| 3JA9 | A | 12 | 17 | 0.717 | 0.667 | 16/24 | 22.00 |
| 4ZTD | A | 15 | 17 | 0.856 | 0.842 | 16/24 | 2.20 |
| 5E0V | A | 8 | 17 | 0.580 | 0.474 | 16/24 | 2.07 |
| 6FCM | A | 10 | 17 | 0.725 | 0.588 | 16/24 | 2.80 |
| 9VGW | A | 9 | 17 | 0.614 | 0.526 | 16/24 | 2.70 |
| 1W60 | A | 11 | 16 | 0.679 | 0.632 | 15/24 | 3.15 |
| 5E0T | A | 9 | 16 | 0.679 | 0.529 | 15/24 | 2.67 |
| 6K3A | A | 6 | 16 | 0.542 | 0.333 | 15/24 | 2.30 |
| 2ZVL | A | 8 | 15 | 0.630 | 0.500 | 14/24 | 2.50 |
| 3TBL | A | 9 | 15 | 0.648 | 0.500 | 14/24 | 2.90 |
| 3WGW | A | 8 | 15 | 0.634 | 0.471 | 14/24 | 2.80 |
| 5E0U | A | 9 | 15 | 0.670 | 0.562 | 14/24 | 1.93 |
| 5YCO | A | 6 | 15 | 0.549 | 0.375 | 14/24 | 2.20 |
| 6CBI | A | 7 | 15 | 0.574 | 0.389 | 14/24 | 2.75 |
| 6FCN | A | 9 | 15 | 0.648 | 0.500 | 14/24 | 3.22 |
| 6QC0 | A | 6 | 15 | 0.537 | 0.333 | 14/24 | 3.50 |
| 6QCG | A | 8 | 15 | 0.630 | 0.500 | 14/24 | 3.40 |
| 7KQ0 | A | 6 | 15 | 0.537 | 0.333 | 14/24 | 2.40 |
| 2ZVM | A | 7 | 14 | 0.584 | 0.438 | 13/24 | 2.30 |
| 4D2G | A | 10 | 14 | 0.705 | 0.625 | 13/24 | 2.65 |
| 4RJF | A | 6 | 14 | 0.543 | 0.375 | 13/24 | 2.01 |
| 5MAV | A | 6 | 14 | 0.543 | 0.375 | 13/24 | 2.58 |
| 5MLO | A | 9 | 14 | 0.663 | 0.600 | 13/24 | 1.96 |
| 5MLW | A | 7 | 14 | 0.584 | 0.438 | 13/24 | 2.45 |
| 6HVO | A | 6 | 14 | 0.543 | 0.375 | 13/24 | 2.10 |
| 8GCJ | A,D | 8 | 24 | 0.517 | 0.308 | 13/24 | 2.85 |
| 9T03 | A | 9 | 14 | 0.662 | 0.562 | 13/24 | 2.79 |
| 1VYJ | A | 8 | 13 | 0.594 | 0.444 | 12/24 | 2.80 |
| 9NE9 | D | 6 | 12 | 0.528 | 0.353 | 12/24 | 3.88 |
| 9NE6 | B | 6 | 11 | 0.618 | 0.462 | 11/24 | 3.11 |
| 8UI7 | H | 7 | 10 | 0.567 | 0.412 | 10/24 | 4.20 |
| 3VKX | A | 4 | 10 | 0.600 | 0.400 | 9/24 | 2.10 |
| 6GWS | A | 8 | 10 | 0.667 | 0.533 | 9/24 | 2.90 |

## 2. AOH1996 site recovery

Overlap between the three-seed consensus pocket and the 24 AOH1996 ground-truth residue numbers. 8GLA and 8GL9 are PCNA fine-tuning structures, so their numbers are sanity checks and not validation.

| PDB | supported overlap | core overlap | chains | gate | flag |
|---|---:|---:|---|---|---|
| 8YJQ | 23/24 | 19/24 | A | PASS |  |
| 8GL9 | 20/24 | 19/24 | A | PASS |  |
| 8GLA | 20/24 | 20/24 | A | PASS | POSITIVE_CONTROL |
| 8YJH | 20/24 | 19/24 | A | PASS |  |
| 8YJR | 20/24 | 18/24 | A | PASS |  |
| 8YJS | 20/24 | 18/24 | A | PASS |  |
| 8YJU | 20/24 | 18/24 | A | PASS |  |
| 8YJW | 20/24 | 19/24 | A | PASS |  |
| 9CL7 | 20/24 | 17/24 | B | PASS |  |
| 9O6R | 20/24 | 19/24 | A | PASS |  |
| 8YJV | 19/24 | 18/24 | A | PASS |  |
| 9CG4 | 19/24 | 17/24 | B | PASS |  |
| 9CHM | 19/24 | 16/24 | B | PASS |  |
| 9IIN | 19/24 | 17/24 | H | PASS |  |
| 9UIQ | 19/24 | 17/24 | H | PASS |  |

Structures recovering >=5 AOH residues: **98** of 104.

## 3. Cross-conformer score spread

Mean residue score over each reference residue set, averaged across the three frozen seeds, one value per deposited structure.

| residue set | spread across structures |
|---|---|
| AOH1996 site (24 residues) | min 0.465 / median 0.530 / max 0.592 / sd 0.030 |
| frozen 1W60 candidate core (11 residues) | min 0.494 / median 0.558 / max 0.616 / sd 0.025 |
| whole-protein background | min 0.274 / median 0.298 / max 0.337 / sd 0.016 |

AOH site minus whole-protein background, per structure: min 0.168 / median 0.220 / max 0.284 / sd 0.021

A consistently positive contrast means the model concentrates signal at the AOH site in most conformers — foreground-versus-background, the same quantity the recorded `disc_score` measures. It is **not** an apo-versus-holo discriminator and does not indicate opening.

## Interpretation limits

- Deposited conformers are a ligand- and crystal-packing-selected sample, not a thermodynamic ensemble. Spread here bounds what static scoring can see; it does not substitute for the MD that remains unrun.
- Structures carrying an `assembly_warning` in the crawl manifest do not contain a complete PCNA ring in the deposited file. A two-subunit interface pocket cannot appear in a single-chain entry, so an absent cluster there is uninformative.
- The candidate pocket is a DBSCAN cluster computed after the fact. The network receives no gradient from it and was never trained to delimit a pocket.

Flat table: `results/pcna_expanded_2026_12/expanded_summary.csv`
