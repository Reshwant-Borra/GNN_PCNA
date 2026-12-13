# GNN-PCNA — Literature Review and the Pocket Gap

**Written:** 2026-08-26 · **For:** Advay
**Question it answers:** *What do we actually have, why have we not got the pocket we need, and why is the GNN not trained to find a location?*

Plain language, real vocabulary. Every technical word is defined the first time it appears and again in the glossary (§10). Every number is traceable to a file in this repo (§11).

---

## 0. The 30-second version

We built a **residue scorer**, and then we asked it to be a **pocket finder**. Those are not the same job, and the gap between them is where the project is stuck.

The network takes one frozen snapshot of PCNA and gives every amino acid a number from 0 to 1 meaning *"does this residue look like it lines a ligand-binding site?"* It does that reasonably well. It was never given a training signal for **where the pocket is as an object** — no loss term rewards it for grouping residues into one contiguous cavity, and none rewards it for noticing that a site is **closed now but can open**. The "location" we hand to molecular dynamics is not the network's output. It is produced afterwards by clustering the high-scoring residues with **DBSCAN** — a geometric post-processing step the model never saw during training.

So the two halves of the thesis break apart:

- **"There is a site here"** — the model supports this, weakly on PCNA specifically.
- **"That site is cryptic (it opens)"** — the model contributes *nothing* to this, by construction. It only ever sees one static structure. That claim was assigned entirely to MD, and the MD that was supposed to prove it has not yet validly run.

---

## 1. Background: what the field means by "the pocket we need"

### 1.1 The target

**PCNA** (proliferating cell nuclear antigen) is the DNA replication **sliding clamp** — a ring-shaped **homotrimer** (three identical protein chains forming one closed ring) that encircles DNA and acts as the docking platform for the replication and repair machinery (Tsurimoto 1999). It is overexpressed across breast, colorectal and lung tumours, which makes it a desirable cancer target.

It is also a classically **"undruggable"** one. Most of its surface is flat **protein–protein interaction (PPI)** interface — the PIP-box front face and the **IDCL** (interdomain connecting loop). Flat interfaces have nothing for a small molecule to grip; this is the general problem reviewed in Scott et al. 2016 (*Nat Rev Drug Discov*).

The thing that changed the picture is **AOH1996** (ligand code **ZQZ**, co-crystallised with PCNA in **PDB 8GLA**, PMID 37531956), a compound that reached clinical testing. It binds at a pocket formed **between two subunits of the ring**. That is the existence proof: a targetable pocket on PCNA is real.

### 1.2 What "cryptic" means and why it is hard

A **cryptic pocket** is a cavity that is absent or closed in the **apo** (unbound) structure and opens transiently — often only under thermal motion or when a ligand or cosolvent perturbs it. **Holo** means ligand-bound.

This definition is the whole difficulty: **you cannot see a cryptic pocket in the structure where it matters.** In the apo crystal, it is not there. Detecting it requires sampling motion, not inspecting geometry. The literature converges on this point from several directions:

- **Shan et al. 2022** (*PLoS Comput Biol*, 10.1371/journal.pcbi.1009817) — long unbiased simulations of how a small molecule actually reaches a cryptic site; the opening is a rare event coupled to binding, not a standing feature of the apo state.
- **Zuzic et al. 2022** (*Structure*, 10.1016/j.str.2022.05.006) — cryptic pockets in the SARS-CoV-2 spike were uncovered with **cosolvent / mixed-solvent MD** (benzene probes, SWISH-style), i.e. plain MD was not enough; the solvent had to be doped to pry the sites open.
- **Brotzakis et al. 2021** (*Chem Sci*, 10.1039/d1sc00244a) — intermediate states along a spike-opening pathway needed cryo-EM data *plus* enhanced-sampling simulation to resolve.
- **Meller et al. 2023** (*Front Mol Biosci*, 10.3389/fmolb.2023.1171143) — a cryptic pocket found in an **AI-predicted** PPM1D structure, but found by simulating that structure, not by reading it.
- **Ni et al. 2020** (*Chem Sci*, 10.1039/d0sc05131d) — cryptic *allosteric* sites recovered via reversed allosteric communication, again a dynamics-based argument.

The methodological lesson from all five: **the pocket is a property of the ensemble, not of the snapshot.** Any method that reads one static structure is, at best, generating a hypothesis about where to look.

### 1.3 What machine learning contributes, and what it does not

Two families exist in the literature:

1. **Static site predictors** — score residues or grid points on one structure for "ligand-bindingness". Classical examples include conservation+structure hybrids (Capra et al. 2009), druggability assessment (Loving et al. 2014), and modern graph/language-model versions (Zhang et al. 2023, protein-language-model 3D binding-site prediction). Graph neural network machinery here descends from **GATv2/graph attention** (Veličković et al. 2017).
2. **Dynamics-aware cryptic-site predictors** — trained with labels *derived from simulation*, so the target variable is literally "does this residue's local environment open up in MD". **PocketMiner** (Meller et al. 2023, *Nat Commun*) is the reference example; **CryptoSite** (Cimermancic et al. 2016, *JMB*) and **CryptoBench** (Skrhak et al. 2024, *Bioinformatics*) are the standard curated benchmarks. *(These three are cited throughout this repo's docs but their PDFs are not in the local open-access corpus — see §11.)*

**Our model sits in family 1 while the project's claim requires family 2.** That single sentence is the core of §4.

---

## 2. What we have right now

### 2.1 The model

**PocketGNNXL**, ~13.4 M parameters (`src/models/cryptic_gnn.py`):

| Component | What it is |
|---|---|
| Node = one residue | 520 features: 40 hand-crafted (geometry, chemistry, chain one-hot) + 480-dim **ESM2** embedding (`esm2_t12_35M_UR50D`) — ESM2 is a protein language model, so half the input is sequence context, not structure |
| Edges | spatial contacts within 8 Å + sequential (i, i+1) backbone links |
| Layers | GATv2 attention, dual branch (5 + 4 layers), plus a **virtual node** broadcasting whole-protein context back to every residue |
| Output | one **sigmoid** score in (0,1) per residue |

**Training objective** (`cryptic_gnn.py:354-431`) — this matters for §4:

```
pocket_loss = focal_loss(per-residue)             # gamma=2.0, alpha auto = 1 - positive_fraction
            + 0.05 * ranking_loss(pos vs neg pairs, margin 0.2)
            + 0.10 * symmetry_loss   (optional; equalises scores across equivalent chains)
```

All three terms are **per-residue or per-residue-pair**. There is no term over a *set* of residues, no term over *geometry of the predicted group*, and no term comparing an apo structure to a holo structure.

### 2.2 The data

- **Training split**: CryptoSite-derived structures, homology-clean via MMseqs2 at 30 % identity — **43 train / 6 validation / 6 test proteins**, 49 structural components (`data/splits/cryptosite_homology30_split.json`). Leakage audit passes (`data/results/homology30_audit.json`).
- **Labels**: a residue is positive if its **Cα atom** is within **6 Å of any heavy atom of the ligand** in the deposited PDB (`src/data_processing/parse_pdb.py:187`). Not expert annotation. The literature standard is any-heavy-atom-to-any-heavy-atom; we use Cα only.
- **PCNA fine-tuning** includes **8GLA**, so the "AOH gate" is a sanity check, not independent validation (LIMITATIONS §4.1).

*(Internal inconsistency worth fixing: `LIMITATIONS.md` §2.2 says 87 CryptoSite proteins, §3.1 says 55, and the frozen homology-clean split contains 55 structures total across the three folds. State one number per artefact.)*

### 2.3 The numbers that are currently defensible

Clean, homology-controlled split, 3 seeds (`data/results/clean_split_evaluation.json`):

| Condition | Test **AUPRC** | 95 % CI | Test AUROC |
|---|---:|---|---:|
| small_geometry | 0.1551 | 0.0549–0.2426 | 0.7626 |
| xl_geometry | 0.1923 | 0.1161–0.2682 | 0.8325 |
| xl_esm_zero | 0.1071 | 0.0465–0.1773 | 0.6815 |
| **xl_esm_full** | **0.2513** | 0.1267–0.3815 | **0.8649** |

**AUPRC** (area under precision–recall) is the honest metric here because pocket residues are rare (~5–15 % of residues); **AUROC** is systematically optimistic under class imbalance. Note that killing ESM2 (`xl_esm_zero`) collapses performance to 0.1071 — **so this is an ESM2-augmented result, not pure structural learning.**

The older, better-looking **AUROC 0.8081 / AUPRC 0.3441 across 13 proteins** is **superseded**: homology leakage was found between train and held-out sets (LIMITATIONS §4.2). Do not quote it. The "6.2× over a 0.0557 trivial baseline" lift belongs to that superseded evaluation.

### 2.4 The frozen PCNA candidate

Three seeds (42/43/44), frozen extraction policy `independent_mcc_rank_fraction_size_weighted_cluster`, on apo **1W60** chain A (`PROJECT_STATUS.md`):

- **CORE (3/3 seeds agree)** — 11 residues: A:25, 26, 38, 39, 40, 41, 42, 44, 45, 46, 47
- **SUPPORTED (≥2/3)** — +5: A:27, 43, 232, 233, 234
- **UNCERTAIN (1/3)** — A:231, 250, 251, 252 (fringe only; must not silently redefine the candidate)
- Mean literal **Jaccard** across seeds: **0.6792**; minimum pairwise **0.6316**
- Verdict: **MODERATE / EXPLORATORY PASS**

### 2.5 The MD package

`md_validation_4070/` v2 — designed so that *it cannot return a false negative*: true apo **1W60** and open control **8GLA** (ZQZ stripped), both rebuilt as **biological homotrimers** with gemmi and hard-failing unless exactly 3 chains appear; AMBER14 / TIP3P / 310 K / PME / HMR 4 fs; **3 × 100 ns per structure = 600 ns**; frozen analysis protocol hashed `587f27cf…`; an automatic **positive-control gate** that prints `Interpretable: False → inconclusive` rather than letting a blind method report "no pocket".

**Status: not run.** Next legitimate step is `./md.sh smoke` (0.1 ns on the RTX 4070). Production is **blocked at Gate-6** (human approval, not recorded).

---

## 3. What was already tried and what it showed

| Attempt | Result | Standing |
|---|---|---|
| GNN on holo 8GLA at AOH pocket | mean score 0.868, top residue #1 of 952 | PASS — but 8GLA is in fine-tuning, so this is a sanity check, not validation |
| GNN on apo 1W60 at *the same* residues | mean score 0.907 | **holo − apo ≈ −0.04** — no apo→holo signal |
| Full PCNA regeneration, clean-split checkpoint | 59 structures, 22 with clusters; top 1W60 cluster = **4 residues**, mean 0.7102, **3 residues** overlapping AOH/MD region; **8GLA gave 0 thresholded clusters** | The AOH pocket is **not recovered as a ranked cluster** |
| **ANM** normal-mode flexibility | apo 0.857 / holo 1.157, **Δ +0.300**; cross-correlation 0.0995 → 0.2093 | Suggestive, coarse harmonic approximation — supporting context only |
| MD on 1AXC, 25 ns, n = 1 | candidate windows were the **most rigid** regions (RMSF 0.074–0.081 nm, 0.59–0.65× reference) | **Void** — invalid test (see §4.6) |
| Extraction-policy search | current LOPO 0.6184 vs best alternative 0.6597 (Δ 0.0413) on **5 benchmark proteins** | No materially better policy; nothing refrozen |

---

## 4. Why we do not have the pocket we need

Eight reasons, in rough order of how much they cost us.

### 4.1 The GNN is a per-residue classifier, not a pocket finder — this is the "location" answer

Ask what the network is punished for getting wrong. The answer is: **one residue at a time.** `focal_loss` compares score-per-residue to label-per-residue. `ranking_loss` compares one positive residue to one negative residue. `symmetry_loss` compares a residue to its symmetry twin. That is the entire supervision.

Nothing in that objective says:

- "these 11 residues should be **one connected cavity**" — no spatial-contiguity term;
- "the pocket is a **set**, and you should be scored on the set" — no set-level or segmentation loss;
- "predict **where the site is**, as coordinates or a volume" — there is no localisation head at all.

So how do we get a location? **We compute it afterwards, outside the model.** `scripts/independent_extraction_gate.py` takes the residue scores, selects the top fraction by rank, then runs **DBSCAN** (eps 6 Å, min_samples 3, min cluster size 3) over the selected residues' Cα coordinates and ranks clusters by `mean_score × sqrt(size)`. That clustering is a hand-chosen geometric heuristic. **The network never saw it, was never optimised through it, and receives no gradient from it.**

This is why the candidate's *core* is stable but its *boundary* wobbles across seeds (Jaccard 0.6792, below the 0.75 internal target): three seeds agree on which neighbourhood is interesting because the per-residue signal is real, and disagree on where the pocket ends because **nothing ever taught any of them what a pocket edge is.** The repo's own robustness audit reached the same conclusion — disagreement is "boundary/extraction/calibration", not model-level collapse.

**In one line:** the model is trained to answer *"is this residue pocket-like?"*, and we are extracting an answer to *"where is the pocket?"* — a question it was never asked.

### 4.2 The labels teach "near a ligand", not "cryptic"

Positives are residues whose **Cα is ≤ 6 Å from a ligand heavy atom in a deposited structure**. Deposited ligand complexes are, by definition, **holo** — pockets already open. So the model learns the appearance of an **open, occupied** binding site.

A cryptic pocket in its apo state is precisely the case where that appearance is *absent*. We are training on the answer key for the wrong exam. Compare PocketMiner, whose labels come from MD-observed openings; that model is asked "will this open?", ours is asked "is this lined with ligand right now?".

Secondary cost: Cα-only proximity is a coarse proxy — a residue with its side chain pointing away but a close Cα is a false positive, and vice versa. LIMITATIONS puts the boundary fuzziness at ~1–2 residues, which is the same order as the seed-to-seed boundary disagreement in §4.1.

### 4.3 One static structure in, so no dynamics out — and `disc_score` does not mean what it looks like

The model sees a single frozen structure. No trajectory, no thermal fluctuation, no time. Therefore a high score means "this looks like known binding-site contexts", never "this will open".

The number that appeared to say otherwise, **`disc_score = 0.741`**, is:

```
disc_score = mean(holo pocket residues, 0.868) - mean(ALL apo residues, 0.127)
```

That is **foreground vs background** — "the model concentrates its signal on this site rather than spreading it over the protein". True, and useful. It is **not** apo vs holo. The actual apo↔holo contrast at **matched pocket residues** is **0.868 − 0.907 ≈ −0.04**: nothing, and if anything pointing the wrong way.

Consequence: the entire "cryptic" half of the thesis was structurally forced onto MD. There was never a fallback.

### 4.4 On PCNA specifically, the signal is real but too thin to call a pocket

From the regenerated clean-split evaluation: the strongest 1W60 cluster is **4 residues** with **3** overlapping the AOH/MD region, and the maximum AOH overlap across all 59 PCNA structures is **3 residues**. On 8GLA — the structure that *contains* the ligand — thresholded clusters came back **zero**.

The honest reading, which the repo already adopts: **residue prioritisation and hypothesis generation, not hidden-pocket discovery.** The AOH1996 pocket is 28 residues across two chains. Recovering 3–4 of them is a lead, not a find.

### 4.5 The target is genuinely one of the hard ones

Two structural facts stack against us:

1. **The AOH1996 pocket only exists at a two-subunit interface.** It is not a feature of a monomer. Any analysis run on a single chain, or on a crystallographic **asymmetric unit** that does not reconstruct the biological ring, is looking at a molecule where the pocket physically does not exist. This bit the MD pipeline once already (§4.6) and remains a live hazard anywhere the older static utilities read deposited chains directly.
2. **PCNA is a flat PPI surface** (Scott et al. 2016), so both classical pocket detection and a model trained mostly on well-formed enzyme cavities are working out of distribution.

Interesting supporting note from the corpus, unused so far: De Biasio et al. showed by NMR that **human PCNA is less stable and more dynamic than its yeast counterpart** (2011, 10.1371/journal.pone.0016600) and characterised its interactions in solution (2012, 10.1371/journal.pone.0048390). That is independent, experimental evidence that this ring has exploitable internal motion — the kind of orthogonal support §7 argues for.

### 4.6 The experiment that was supposed to carry the claim was invalid

The only production MD to date (1AXC, 25 ns) reported that the candidate windows were the most rigid regions in the protein. That result is **void**, not negative. Six stacked defects, each independently disqualifying (`GNN_PCNA_Failure_Assessment_2026-07.md` §5):

| # | Defect |
|---|---|
| M1 | **Wrong apo structure** — 1AXC is the PCNA–p21 complex; simulating it "peptide-deleted" relaxes away from a *bound* conformation. True apo is 1W60. (An earlier draft used 5E0V, which is the S228I disease variant + FEN1 peptide — also not apo.) |
| M2 | **No positive control** — the known-open 8GLA pocket was never simulated, so "no opening" could equally mean "blind method" |
| M3 | **Wrong residues measured** — arbitrary "novel windows", not the validated AOH pocket |
| M4 | **n = 1, ~20–25 ns** — cryptic opening is a ns–µs rare event; this cannot sample it |
| M5 | Solvated topology not saved → not re-analysable |
| M6 | **Numerically corrupt analysis** — RMSF computed about frame 0 instead of the mean, and no **PBC imaging** before superposition, producing a physically impossible 25 Å RMSD |

Plus a seventh, structural: the apo-vs-control comparison originally simulated each PDB's deposited asymmetric unit — 2 chains for 1W60, 4 for 8GLA — so the two systems were **different molecular assemblies**, and in the apo box the pocket's interface did not exist.

The governing principle, and the sentence to keep: **a test that could not have produced a positive cannot produce an interpretable negative.** All of the above is fixed in the v2 package; the corrected experiment has still not been run.

### 4.7 We cannot yet fully reproduce our own headline lineage

The 520-dim dual-branch model that produced the original headline numbers existed only as compiled **`.pyc`** bytecode with no readable source, no committed checkpoint, and a missing inference driver. Recovery work in August closed a lot of this — the three-seed August handoff now reproduces exactly from recovered seed 42/43/44 checkpoints at score-CSV, extraction, consensus and handoff level — but `PROJECT_STATE.md` still lists as unresolved: the exact 520-dim label manifest, the graph manifest file, an explicit model config, and a **durable retrieval location for the checkpoints** (they are local-only, git-ignored binaries). Historical GNN reproducibility remains **NO-GO**.

**Open item to resolve, flagged honestly:** the July assessment states a virtual-node batching bug (global mean pooled over *all* nodes in a batch, so one protein's global-context node saw another protein's residues) makes retraining **non-optional**, since the old checkpoint predates the fix. The August `RETRAINING_NECESSITY_ASSESSMENT.md` concludes **retraining not justified** — but it is arguing about *extraction-policy robustness*, not about that bug. The fix is present in current source (`cryptic_gnn.py:317-320`). Someone needs to state, in writing, whether the frozen seed 42/43/44 checkpoints were trained **before or after** that fix. If before, the frozen candidate inherits it.

### 4.8 The benchmark is too small to arbitrate method choices

Extraction-policy selection rests on **5 heterogeneous validation proteins** (1GQY, 2HNX, 2K1V, 2WER, 3FU8). The report says so plainly: adequate for rejecting obviously brittle changes, **not** for establishing method optimality. With n = 5, a LOPO difference of 0.0413 is noise. And cross-method comparison to PocketMiner / CryptoSite / CryptoBench is **not valid at all** until we evaluate on their split with their label standard — ours are Cα-proximity labels, theirs are curated cryptic-site annotations.

---

## 5. So: why is the GNN "not trained on how to find a location"?

Because nobody ever wrote a loss for it. Three specific absences:

1. **No localisation target.** The label is a per-residue 0/1. There is no coordinate, no centroid, no volume, no segmentation mask. A model can only learn what it is scored on.
2. **No set-level or geometric term.** The pocket is an *object* — a connected group of residues forming a cavity. Every loss term we use is pointwise or pairwise, so "these residues belong together" is never rewarded and "this residue is an isolated flyer" is never punished. The grouping is bolted on afterwards by DBSCAN.
3. **No state-contrast term.** Nothing compares the model's apo output to its holo output. If we want the model to detect *opening*, the loss has to contain opening. It does not, which is exactly why holo − apo ≈ −0.04.

What we have is closer to a well-calibrated **attention map** than a detector: it tells you which neighbourhood deserves a look. It is a genuinely useful prior. It is not, and was never built to be, an answer.

---

## 6. What the literature says would actually work

| Approach | What it fixes | Reference |
|---|---|---|
| **Train on MD-derived cryptic labels** (PocketMiner-style) | Puts "does it open?" *into* the objective instead of leaving it to a downstream experiment | Meller et al. 2023 (*Nat Commun*); benchmark: CryptoBench, Skrhak et al. 2024 |
| **Cosolvent / mixed-solvent MD** (benzene or similar probes, SWISH) | Plain MD rarely opens cryptic sites on reachable timescales; probes lower the barrier | Zuzic et al. 2022, 10.1016/j.str.2022.05.006 |
| **Enhanced sampling** — metadynamics, accelerated MD, adaptive sampling on a pocket-opening collective variable | Turns a rare event into an observable one; "it does not open" stays a permitted answer | Brotzakis et al. 2021, 10.1039/d1sc00244a; Hertig et al. 2016, 10.1371/journal.pcbi.1004746 |
| **Long unbiased MD of the binding process** | Shows the mechanism, not just the endpoint | Shan et al. 2022, 10.1371/journal.pcbi.1009817 |
| **Orthogonal static triangulation** — fragment/hotspot mapping, druggability scoring, conservation+structure | Stops the whole claim resting on one model | Loving et al. 2014; Capra et al. 2009 |
| **Precedent that flat/undruggable surfaces do yield** | Sets realistic expectations for PCNA | Kessler et al. 2019 (KRAS), 10.1073/pnas.1904529116; Scott et al. 2016 |
| **Experimental dynamics evidence for this exact protein** | Independent support that human PCNA is mobile | De Biasio et al. 2011/2012 |

---

## 7. What would actually change the outcome — ranked

1. **Run the corrected MD.** `./md.sh smoke` → 3 × 5 ns control-first validation → Gate-6 → production. Read the `Interpretable:` line *before* any other number. This is the single highest-value action available and it is one command away from starting.
2. **If the gate reads `Interpretable: False`,** do not report a negative. Escalate to cosolvent MD or metadynamics on a pocket-opening collective variable, per §6.
3. **Close the retraining question in writing** (§4.7) — before or after the virtual-node fix? One sentence, one artefact.
4. **Add a state-contrast signal** if the model is ever retrained: score apo and holo of the same protein and add a term rewarding the difference at pocket residues. This is the smallest change that would give the network any dynamics awareness at all.
5. **Add a spatial-contiguity or set-level term**, so the pocket boundary is learned rather than DBSCAN'd. Would directly attack the 0.6792 Jaccard.
6. **Move to heavy-atom labels** (any residue heavy atom ≤ 4.5–5 Å to any ligand heavy atom), matching the literature standard and removing the ~1–2 residue boundary fuzz.
7. **Evaluate on CryptoBench with CryptoBench labels** — until then, no cross-method comparison is admissible.
8. **Grow the extraction benchmark past 5 proteins**, or stop treating extraction-policy comparisons as decisions.

---

## 8. What may and may not be said today

**May be said:**
- We have an ESM2-augmented GNN that prioritises residues, with homology-clean held-out **AUPRC 0.2513 (95 % CI 0.1267–0.3815) / AUROC 0.8649** across 3 seeds.
- It reproducibly concentrates signal on the known AOH1996 site in holo PCNA.
- Three seeds independently converge on the same physical candidate core on apo 1W60 (11 residues 3/3, 16 residues ≥2/3).
- The first MD cycle produced **no interpretable dynamics result**; the causes are fully characterised and fixed in v2.
- ANM is **suggestive** that the AOH site is more flexible in the ligand-associated state (Δ +0.300).

**May not be said:**
- That any PCNA site has been **shown to be dynamic or cryptic by MD**.
- That the candidate windows are **novel** pockets (some abut known p21/PIP contacts; the overlap review has to happen before the word is used).
- Any **druggability or therapeutic** claim from computation alone.
- Any comparison to PocketMiner / CryptoSite / CryptoBench numbers.

---

## 9. The honest summary

Nothing here is a scientific failure. The model does the job it was trained for, and does it about as well as a 43-protein training set and Cα-proximity labels permit. The project stalled because **the claim it wants to make lives one level above the objective the model was optimised for** — location and dynamics were expected to fall out of a residue-level classifier, and they do not fall out of anything; they have to be built in or measured. We chose to measure them, which was correct, and then the measurement was mis-designed, which is fixable and largely already fixed.

The gap is not "the GNN is bad". The gap is **"the GNN answers a different question than the one on the poster"**, and the experiment that answers the real question has not been run yet.

---

## 10. Glossary

| Term | Plain meaning |
|---|---|
| **Apo / holo** | Unbound (usually closed) / ligand-bound (usually open) |
| **Cryptic pocket** | A cavity that is closed or absent in the apo structure and opens transiently |
| **Homotrimer** | Three identical chains forming one functional unit — PCNA's ring |
| **Asymmetric unit** | The minimal repeating piece in a crystal; may be less (or more) than the biological assembly |
| **Biological assembly** | The real functional molecule, rebuilt by applying crystal symmetry |
| **IDCL** | Interdomain connecting loop — a known-flexible PCNA loop and a major PPI site |
| **PIP-box** | The peptide motif partners use to dock onto PCNA's front face |
| **PPI** | Protein–protein interaction; interfaces are flat and hard to drug |
| **GNN / GATv2** | Graph neural network; residues are nodes, contacts are edges, attention weights neighbours |
| **ESM2** | A protein language model; supplies 480 of our 520 per-residue features |
| **Virtual node** | An extra node connected to everything, carrying whole-protein context |
| **Focal loss** | Cross-entropy reweighted to focus on rare/hard cases — here, rare pocket residues |
| **Ranking loss** | Penalty when a negative residue outscores a positive one |
| **DBSCAN** | Density clustering; groups nearby high-scoring residues into candidate pockets. Post-processing, not learned |
| **Jaccard** | Overlap between two sets: intersection ÷ union. 1.0 = identical |
| **AUROC / AUPRC** | Ranking-quality metrics. AUPRC is the honest one when positives are rare |
| **LOPO** | Leave-one-protein-out cross-validation |
| **RMSD / RMSF** | Whole-structure drift over time / per-residue mobility about its mean. Low RMSF = rigid |
| **SASA** | Solvent-accessible surface area — a proxy for "is this site open to water?" |
| **DCCM** | Dynamic cross-correlation matrix — which parts move together |
| **PBC imaging** | Reassembling molecules that wrap across the periodic simulation box before measuring geometry. Skipping it produces the 25 Å artefact |
| **ANM** | Anisotropic network model — cheap spring-based estimate of intrinsic flexibility; suggestive, not sampling |
| **Positive control** | Simulating a *known-open* pocket to prove the method can see opening at all |
| **Enhanced sampling** | Metadynamics / accelerated MD / cosolvent MD — techniques that make rare events happen faster |
| **Cosolvent (mixed-solvent) MD** | Simulating with small organic probe molecules in the water to pry cryptic sites open |

---

## 11. Sources

### 11.1 From this repo's open-access corpus (`data/literature/corpus_manifest.json`, 121 items)

| Ref | DOI |
|---|---|
| Tsurimoto 1999 — PCNA binding proteins | 10.2741/tsurimoto |
| De Biasio et al. 2011 — reduced stability / increased dynamics in human PCNA | 10.1371/journal.pone.0016600 |
| De Biasio et al. 2012 — PCNA interactions in solution by NMR | 10.1371/journal.pone.0048390 |
| Scott et al. 2016 — small molecules, big targets (PPI challenge) | 10.1038/nrd.2016.29 |
| Kessler et al. 2019 — drugging an undruggable pocket on KRAS | 10.1073/pnas.1904529116 |
| Shan et al. 2022 — how does a small molecule bind at a cryptic site? | 10.1371/journal.pcbi.1009817 |
| Zuzic et al. 2022 — cryptic pockets in SARS-CoV-2 spike (cosolvent MD) | 10.1016/j.str.2022.05.006 |
| Brotzakis et al. 2021 — intermediate states in spike opening | 10.1039/d1sc00244a |
| Meller et al. 2023 — cryptic pocket in AI-predicted PPM1D | 10.3389/fmolb.2023.1171143 |
| Ni et al. 2020 — cryptic allosteric sites, reversed allosteric communication | 10.1039/d0sc05131d |
| Hertig et al. 2016 — atomic-level allostery mechanisms with MD | 10.1371/journal.pcbi.1004746 |
| Loving et al. 2014 — structure-based druggability assessment | 10.1371/journal.pcbi.1003741 |
| Capra et al. 2009 — binding sites from conservation + 3D structure | 10.1371/journal.pcbi.1000585 |
| Salmaso & Moro 2018 — docking to MD in ligand recognition | 10.3389/fphar.2018.00923 |
| Zhang et al. 2023 — protein-language-model 3D binding-site prediction | 10.48550/arXiv.2312.03016 |
| Veličković et al. 2017 — Graph Attention Networks | arXiv:1710.10903 |

### 11.2 Cited in repo docs; PDFs **not** in the local corpus — obtain before formal write-up

- **PocketMiner** — Meller et al. 2023, *Nature Communications* (MD-derived cryptic-pocket labels)
- **CryptoSite** — Cimermancic et al. 2016, *J Mol Biol* (our training structures derive from this set; labels recomputed)
- **CryptoBench** — Skrhak et al. 2024, *Bioinformatics* (apo–holo backbone RMSD at cryptic sites 0.45–22.45 Å; 67 % of pairs < 3 Å)
- **AOH1996 / 8GLA** — PMID 37531956 · **1AXC / PCNA–p21** — Gulbis et al. 1996, PMID 8861913 · **5E0V / S228I+FEN1** — Duffy et al. 2016, PMID 26688547
- **Eyal et al. 2006** — ANM vs full-MD RMSF correlation r ≈ 0.6–0.8

### 11.3 Internal evidence used in this document

`PROJECT_STATUS.md` · `PROJECT_STATE.md` · `LIMITATIONS.md` · `GNN_PCNA_Failure_Assessment_2026-07.md` · `FINAL_BENCHMARK_ELIGIBILITY_REPORT.md` · `reports/strong_robustness_20260815/RETRAINING_NECESSITY_ASSESSMENT.md` · `src/models/cryptic_gnn.py` (loss functions, lines 354–431; virtual node, 317–320) · `src/data_processing/parse_pdb.py:187` (labeling rule) · `scripts/independent_extraction_gate.py` (DBSCAN extraction) · `data/splits/cryptosite_homology30_split.json` · `data/results/clean_split_evaluation.json` · `md_validation_4070/` (v2 package, frozen protocol `587f27cf…`)

---

*Read `PROJECT_STATUS.md` for the live gate state before acting on anything here. Where this document cites `file:line`, spot-check it — the repo moves.*
