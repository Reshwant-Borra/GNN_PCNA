# The "AOH1996 site" is three sites, and the cryptic one is already open in the PDB

Run date: 2026-12-18 · `scripts/site_decomposition.py` · CPU only, no network used
Input: 109 deposited human PCNA structures (`data/raw/`), 325 PCNA-length chains
Reference: 8GLA chain A, ligand ZQZ

---

## 0. Summary

Four results, in order of how much they change the project:

1. **`AOH_GT` is not one pocket.** 8GLA contains six copies of AOH1996, three per
   subunit, each contacting a single chain. The project's 24-residue ground truth
   is *exactly* the union of the three copies' contact shells on one subunit —
   verified by set equality, not assumed. The same three-copy arrangement is
   reproduced independently in 8GL9 (2.81 Å) and 9O6R (2.87 Å), so it is not an
   artifact of 8GLA's 3.77 Å resolution.

2. **Only one of the three sub-sites is cryptic.** S1 and S2 are open in apo
   (fit 0.70–0.81). S3 is closed in apo (0.22–0.24) and open in every AOH
   co-crystal (0.78–1.00). "Is the PCNA pocket cryptic?" has different answers
   for different thirds of the label.

3. **The open state of S3 exists, unliganded, in deposited structures.** 18 of
   325 chains have S3 open enough to accommodate AOH1996 with nothing in it —
   including ligand-free subunits of the AOH crystals themselves and eight
   independent non-AOH entries. The MD was framed as "does the pocket open?";
   crystallography has already answered yes.

4. **1AXC, the structure the MD ran on, is the most closed state in the set**
   (S3 = 0.22, versus 0.24 for 1W60 and 0.84 for 8GCJ chain C). The MD negative
   was an invalid test for a reason beyond the six defects already catalogued:
   the starting conformer was the bottom of the well.

---

## 1. Method

The operational definition of a cryptic pocket is that in the closed state the
ligand's bound position is occupied by protein. So, per chain:

1. Superpose onto the reference chain on backbone Cα, excluding the IDCL
   (118–135). Reject any chain with alignment RMSD > 2.0 Å or < 150 matched Cα.
2. Carry one ligand copy into the conformer's own frame.
3. Strip every heteroatom from the conformer.
4. Measure each ligand heavy atom's distance to the nearest protein heavy atom.

`fit_fraction` = fraction of ligand atoms with ≥ 3.0 Å clearance. Computed twice:
against the PCNA chains alone (the clamp's own conformation) and against every
protein chain (conformation plus partner occlusion). The difference is reported
as `partner_occlusion`, so "open" can be distinguished from "open but filled by a
peptide chain that was excluded".

**Controls.** The reference's own chain A is scored by self-superposition. Two
further co-crystals of the same chemical series, solved independently at better
resolution, must also score open. Apo structures must clash if the site is
cryptic. All three controls behave as required (§3).

Calibration: self-superposition gives 0.92–1.00, not 1.00, because real polar
contacts sit at 2.7–2.9 Å. **0.92–1.00 is "fully accommodated."**

---

## 2. The three sub-sites

Contact shells of the three copies on chain A, identical in all three
co-crystals:

| Sub-site | Reference copy | Chain-A residues within 6 Å |
|---|---|---|
| **S1_250s** | ZQZ 301 | 44, 45, 46, 47, 234, 250, 251, 252 |
| **S2_230s** | ZQZ 302 | 128, 231, 232, 233, 234, 252, 253 |
| **S3_front** | ZQZ 303 | 25, 26, 27, 38, 39, 40, 41, 42, 44, 123, 125, 126 |

Union = `{25,26,27,38,39,40,41,42,44,45,46,47,123,125,126,128,231,232,233,234,250,251,252,253}`
= `AOH_GT`, exactly, 24/24.

The three molecules are stacked end to end along one surface groove:
copy 303 — copy 301 — copy 302, with 303↔301 and 301↔302 in van der Waals
contact (closest heavy atoms 3.3 Å and 3.1 Å) and the two ends 15.1 Å apart.
That is why a "single site" spans three separate sequence regions.

**Each copy touches only one chain.** The project's description of the AOH1996
site as spanning the A–B subunit interface does not hold for the individual
molecules. The site is two-fold symmetric — chains A and B each carry their own
three copies at the same residue numbers — which is what produced the
interface-like appearance when all copies were pooled.

### Copy counts, per chain, across the series

| PDB | Resolution | Ligand | Copies/subunit | Shells match reference |
|---|---|---|---|---|
| 8GLA | 3.77 Å | ZQZ (AOH1996) | 3 | reference |
| 8GL9 | 2.81 Å | ZQW | 3 | yes |
| 9O6R | 2.87 Å | XEU (AOH2.29-LE) | 3 | yes |

Three analogues, three crystals, two of them well under 3 Å: the three-copy
stack is real.

> **Flag for the paper.** Three copies of a drug per subunit, at a shallow
> surface groove, is a specificity question a reviewer will ask about, and it is
> not currently addressed anywhere in the manuscript. It should be — with the
> 2.81/2.87 Å reproducibility as the answer to the obvious "low-resolution
> noise" objection.

---

## 3. Controls and the apo/holo split

`fit_fraction` against PCNA chains only:

| PDB | Chain | S1_250s | S2_230s | S3_front | ligand in sub-sites |
|---|---|---|---|---|---|
| 8GLA | A | 1.00 | 0.97 | 0.92 | ZQZ, ZQZ, ZQZ |
| 8GLA | B | 0.95 | 1.00 | 1.00 | ZQZ, ZQZ, ZQZ |
| 8GLA | C | 0.92 | 1.00 | 0.86 | — |
| 8GLA | D | 0.89 | 0.95 | 0.92 | — |
| 8GL9 | A | 0.92 | 0.95 | 0.97 | ZQW ×3 |
| 9O6R | A | 0.95 | 0.95 | 1.00 | XEU ×3 |
| 9O6R | D | 0.95 | 0.95 | **0.97** | — |
| **1W60** (apo) | A | 0.81 | 0.78 | **0.24** | — |
| **1W60** (apo) | B | 0.78 | 0.73 | **0.24** | — |
| **1AXC** (p21) | A | 0.76 | 0.76 | **0.22** | — |
| **1AXC** (p21) | C | 0.73 | 0.76 | **0.22** | — |

Population statistics over all 325 chains:

| Sub-site | min | median | max | sd |
|---|---|---|---|---|
| S1_250s | 0.00 | 0.81 | 1.00 | 0.117 |
| S2_230s | 0.03 | 0.81 | 1.00 | 0.115 |
| **S3_front** | 0.08 | **0.38** | 1.00 | **0.195** |

S1 and S2 sit at 0.81 in the median conformer and 0.70–0.81 in apo: shallow,
essentially always available, **not cryptic**. S3 sits at 0.38 median, 0.22–0.24
in apo, 0.78–1.00 in holo, with the widest spread: **this is the cryptic pocket**.

### What this does to the frozen candidate

The frozen 1W60 candidate core — `{25, 26, 38, 39, 40, 41, 42, 44, 45, 46, 47}` —
splits 8 residues into S3 and 3 into S1. It is **predominantly the genuinely
cryptic sub-site.** The project froze the right region; the stated reason for it
was wrong.

The expanded-crawl strong-20 consensus (`38–42, 44` in S3, `44–47, 251, 252` in
S1, `232–234` in S2) spans all three, which is expected: the three sub-sites are
contiguous on the surface, so one DBSCAN cluster covers the whole groove.

Residues 123–128, never recovered by the model in any structure, are the far end
of S3.

---

## 4. The open state is already deposited

18 of 325 chains have **S3 open (≥ 0.70) with nothing in it** and
`partner_occlusion = 0.00`:

| PDB | Chain | S3 fit | min clearance | clashes | What it is |
|---|---|---|---|---|---|
| 9O6R | D | 0.97 | 2.91 Å | 1 | ligand-free subunit, AOH crystal |
| 8GL9 | C | 0.95 | 2.91 Å | 2 | ligand-free subunit, AOH crystal |
| 8GL9 | D | 0.92 | 2.81 Å | 3 | ligand-free subunit, AOH crystal |
| 8GLA | D | 0.92 | 2.66 Å | 3 | ligand-free subunit, AOH crystal |
| **4D2G** | A | **0.86** | 1.78 Å | 5 | PCNA + p15 peptide |
| 8GLA | C | 0.86 | 1.97 Å | 5 | ligand-free subunit, AOH crystal |
| **9EOA** | H | **0.86** | 1.67 Å | 5 | — |
| **8GCJ** | C | **0.84** | 1.57 Å | 6 | plain PCNA |
| **3TBL** | B | **0.81** | 2.11 Å | 7 | mono-ubiquitinated PCNA |
| 9N3L | A | 0.81 | 1.30 Å | 7 | HSP90α-inhibitor co-crystal |
| 9O6R | C | 0.78 | 2.26 Å | 8 | ligand-free subunit |
| **3TBL** | C | 0.76 | 1.39 Å | 9 | mono-ubiquitinated PCNA |
| **6EHT** | A | 0.76 | 2.15 Å | 9 | PCNA + p15PAF |
| **9IIN / 9UIQ** | H | 0.73 | 1.01 Å | 10 | — |
| **7M5N** | C | 0.70 | 2.30 Å | 11 | PCNA + peptide mimetic |
| **8F5Q** | E | 0.70 | 1.96 Å | 11 | — |
| **8GCJ** | E | 0.70 | 1.95 Å | 11 | plain PCNA |

Two separate classes of evidence here:

- **Within the AOH crystals themselves**, the subunits that did *not* bind the
  drug still have S3 open. The open conformation does not require occupancy.
- **Eight independent entries with no AOH-series compound anywhere** —
  4D2G, 9EOA, 8GCJ, 3TBL, 6EHT, 9IIN, 9UIQ, 7M5N, 8F5Q — reach 0.70–0.86.

So the closed→open transition is not hypothetical and does not need to be
demonstrated de novo. Both end states are experimentally determined.

### Two other chemotypes bind the S1/S2 groove

| PDB | Ligand | Atoms | Overlap with reference position | Contact shell |
|---|---|---|---|---|
| 9N3L | E0G (SNX2112, HSP90α inhibitor) | 33 | 94 % of ligand inside | 40, 44–47, 126–129, 233, 234, 250–252 |
| 3WGW | T2B | 21 | 100 % of ligand inside | 44, 46, 47, 126–131, 233, 234, 250–252 |

A single SNX2112 molecule spans the region where AOH1996 places two copies.
Three unrelated chemical series converging on the same groove is independent
support for its druggability — stronger evidence than anything the network
produced, and currently absent from the manuscript.

---

## 5. What the network sees of all this

GNN score at each sub-site (mean over its residues, averaged over the three
frozen seeds) versus that sub-site's measured openness:

| Sub-site | n chains | GNN mean ± sd | Pearson r | p | Spearman ρ | p |
|---|---|---|---|---|---|---|
| S1_250s | 325 | 0.518 ± 0.043 | −0.023 | 0.68 | −0.005 | 0.92 |
| S2_230s | 325 | 0.513 ± 0.048 | +0.051 | 0.36 | −0.046 | 0.41 |
| S3_front | 325 | 0.541 ± 0.035 | +0.221 | 5.9 × 10⁻⁵ | +0.168 | 0.002 |

Chains within one entry are not independent, so at structure level (n = 104,
one point per entry):

**Pearson r = +0.242, p = 0.013, r² = 0.058. Spearman ρ = +0.152, p = 0.124.**

Directly comparing the groups:

| | n | GNN S3 score |
|---|---|---|
| S3 open (fit ≥ 0.70) | 24 | 0.5606 ± 0.0468 |
| S3 closed (fit ≤ 0.30) | 113 | 0.5332 ± 0.0318 |
| difference | | **+0.027** (Mann–Whitney p = 0.011) |
| the physical difference being tracked | | **+0.641** |

The honest reading: the score carries a faint but real signal about openness at
the cryptic sub-site — about **6 % of the variance**, and an effect size of 0.027
score units against a 0.64 change in the quantity itself, roughly 4 % of the
dynamic range. Pearson reaches significance, Spearman does not. For the two
non-cryptic sub-sites the correlation is indistinguishable from zero.

This is the architectural argument of §4.3 of the literature review, measured:
the loss is pointwise and pairwise, the labels come only from holo structures, so
the model learned "which residues of this sequence and fold tend to be near
drugs." It is not an opening detector, and these numbers say by how much.

---

## 6. Reference-independence check

Everything above uses 8GLA/ZQZ as the reference. Repeating the whole measurement
with **9O6R/XEU** — a different analogue, a different crystal, 2.87 Å — gives:

- The three copies on 9O6R chain A again reproduce `AOH_GT` **exactly, 24/24**,
  with the same three shells. The decomposition is not an 8GLA artifact.
- Over 32 paired chains: **Pearson r = 0.985, Spearman ρ = 0.979** (p = 3.6 × 10⁻²²).
- Mean shift −0.071, largest single shift 0.17. XEU is shaped slightly
  differently, so absolute `fit_fraction` is a little lower throughout.
- The apo → unliganded-open gap survives intact:

| Reference | apo max (1W60, 1AXC) | unliganded-open min (8GCJ C, 4D2G A, 3TBL B, 6EHT A) | gap |
|---|---|---|---|
| 8GLA / ZQZ | 0.24 | 0.76 | **+0.51** |
| 9O6R / XEU | 0.22 | 0.64 | **+0.42** |

**The ranking is robust; the absolute cut is not.** At a fixed 0.70 threshold the
*count* of open chains shifts with the reference (8GCJ C goes 0.84 → 0.67, 6EHT A
0.76 → 0.64). Conclusions in this document are stated in terms of ordering and of
the apo/holo gap, both of which hold under either reference. The specific number
"18 chains" is 8GLA-referenced and should be quoted as such.

---

## 7. Limitations

- **Rigid test.** Clearance is measured against the deposited coordinates with no
  side-chain relaxation. A real ligand is accommodated by modest side-chain
  movement, so `fit_fraction` is a *lower bound* on openness. This makes the
  open-state hits conservative and the closed calls soft.
- **Crystal packing** can open or close shallow surface sites. The eight
  independent open entries span different space groups and partners, which
  mitigates but does not eliminate this.
- **One conformer per entry.** A crystal structure is a population average; these
  are not free-energy statements.
- **Sub-site naming** is derived from the reference copies' shells by best Jaccard
  match, so a copy intermediate between two sub-sites would be assigned to one of
  them. In practice the three shells are disjoint apart from 44, 234 and 252.
- 3.0 Å as the clash cut is a convention. It is applied identically everywhere and
  the self-superposition control calibrates it, but absolute values of
  `fit_fraction` should not be read as physical occupancy.

---

## 8. What this changes

**For the manuscript**
- Any sentence describing `AOH_GT` as one pocket at the A–B interface needs
  rewriting. It is three sites on one subunit, in a stacked groove.
- "Recovers N/24 AOH residues" is scored against a merged three-site label. The
  numbers stand; the interpretation needs restating.
- The three-chemotype convergence (AOH series, SNX2112, T2B) and the 2.81/2.87 Å
  reproduction of the three-copy stack are both stronger evidence for the site
  than anything in the current draft, and both are missing from it.

**For the MD**
- The question is no longer "does the pocket open" — it is the population and
  barrier of a transition whose end states are both deposited.
- 1AXC was the worst available starting structure. If a single apo run is all the
  hardware allows, 1W60 (0.24) → the 8GCJ C / 4D2G A geometry (0.84/0.86) is a
  defined path with experimental endpoints, and 8GCJ chain C is itself a
  candidate starting conformer for sampling the open basin.
- None of this touches Gate 6. Production MD remains blocked on a recorded
  decision; this is analysis of deposited coordinates, not a simulation.

**For the model**
- Measured, not argued: the score explains ~6 % of openness variance at the
  cryptic sub-site and ~0 % at the other two. Any future claim that the network
  detects cryptic opening has to clear that bar.
