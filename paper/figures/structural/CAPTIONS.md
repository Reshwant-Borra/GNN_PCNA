# Structural figures: captions and provenance

Rebuild: `python paper/structural_figures/prep_structures.py` then
`python paper/structural_figures/render_figures.py` (needs `pymol-open-source-whl`, gemmi, mdtraj).
All PNGs are 300 dpi, sized for full page width (7.2 in).

Residue sets come from `md_validation_4070/pockets/final_consensus_1w60_20260815.json`
(frozen three-seed consensus) and `md_validation_4070/pockets/aoh1996.json` (≤4.5 Å contacts to ZQZ in 8GLA).
Superposition and MD numbers are in `paper/structural_figures/_prepared/prep_meta.json`.

**Two facts every caption must respect**

1. The ligand in 8GLA is **AOH1996-1LE** (ligand code ZQZ), a derivative of AOH1996, bound to caPCNA. It is not AOH1996 itself.
2. 8GLA was in the **PCNA fine-tuning data**. 18 of the 20 consensus residues (all except S42 and S43) are AOH1996-1LE contact residues. The 1W60 result is therefore a case study at a site the model saw during fine-tuning, not a held-out discovery.

---

### fig_s1_pcna_1w60_candidate_region.png: whole-structure figure
*Human PCNA apo homotrimer (PDB 1W60, 3.15 Å; biological assembly 1) viewed on the front face, the side carrying the IDCL and C-termini. (a) The 16-residue ≥2/3-seed PocketGNNXL consensus region (residues 25–27, 38–47, 232–234; seeds 42/43/44) on PCNA A in blue; symmetry-equivalent residues on PCNA B and C in pale blue. The dashed outline marks the area shown in b. (b) Close-up of the region, viewed along the local surface normal, with side chains as sticks.*

### fig_s2_apo_1w60_vs_holo_8gla.png: apo vs bound comparison
*(a) Apo PCNA (1W60) and (b) caPCNA bound to the AOH1996 derivative AOH1996-1LE (8GLA, 3.77 Å; ligand ZQZ in orange sticks). Biological assemblies are superposed (Cα RMSD 1.11 Å over 710 residues) and shown in the same orientation. Green marks PCNA residues within 4.5 Å of ZQZ in 8GLA, drawn on chains A and B, the two chains that carry ligand in 8GLA; three ZQZ copies stack in each occupied site, and chain C is unoccupied. (c, d) Molecular surface of the PCNA A site in each structure, same camera, with the same residues labelled.*

### fig_s3_consensus_support_closeup.png: support-level close-up
*Candidate region on 1W60 PCNA A, coloured by how many of the three PocketGNNXL seeds (42, 43, 44) place each residue in the extracted pocket. Dark blue: 3/3-seed core (11 residues); mid blue: 2/3 (5); light blue: 1/3 uncertain fringe (4). Right: the same residues on the sequence. Literal boundary agreement across seeds is moderate (mean Jaccard 0.679); the 3/3 core is the higher-confidence region. 18 of the 20 residues are also AOH1996-1LE contact residues in 8GLA.*

### fig_s4_1axc_md_snapshots.png: MD snapshots
*Frames at 0, 10 and 20 ns from the exploratory MD run of PCNA from 1AXC (p21 removed, so not a true apo structure; replicate 1, the only complete 25 ns replicate). Frames are PBC-imaged and superposed on core Cα atoms that exclude the analysed windows; RMSD is measured against frame 0 on that core. (a) Whole trimer, front face. (b) PCNA A close-up in the same orientation. Blue: the three candidate windows analysed in this run (28–32, 206–210, 239–243), which came from an earlier model lineage and are not the frozen 1W60 consensus region. Orange: the IDCL/PIP reference window (118–122). Mean Cα RMSF of the candidate windows was 0.59–0.65× the reference, and no opening is visible. Exploratory only: n = 1 and no positive control.*

### fig_s5_graphical_abstract.png: graphical abstract
*Pipeline overview. (1) 55 CryptoSite structures, with a residue labelled positive if its Cα lies within 6 Å of the ligand. (2) Residue graphs with spatial and sequential edges and 520-dimensional node features (40 structural + 480 ESM2); the thumbnail shows the real Cα graph around the 1W60 site. (3) PocketGNNXL, a dual-branch graph attention network, trained with seeds 42/43/44. (4) Homology-clean split: MMseqs2 clusters at 30% identity, 43/6/6 structures, leakage audit PASS. (5) Case study on apo PCNA 1W60; 8GLA was in fine-tuning. (6) Three-seed targeted consensus. (7) Exploratory 25 ns MD on 1AXC.*
