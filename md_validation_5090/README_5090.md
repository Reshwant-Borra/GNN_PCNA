# Running the PCNA MD validation on an RTX 5090

Everything you type, in order, and what to expect. Written for the person with
the GPU, who did not build this pipeline.

**Nothing about the science changes on this card.** The force field, water
model, temperature, salt, timestep, pocket definition, replicate count,
durations, gates and the frozen analysis protocol are all the originals in
`md_validation_4070/`, run unchanged. This directory adds a CUDA environment
pinned for Blackwell and a preflight that proves the GPU will actually work
before you spend hours finding out it will not. Results from this card are
directly comparable to anything produced on the 4070.

---

## The one thing that is different about a 5090

The 5090 is **Blackwell**: compute capability **12.0**, `sm_120`. OpenMM does
not ship precompiled kernels for it — the CUDA platform compiles them at run
time with **nvrtc**, for whatever architecture it detects. **An nvrtc older
than CUDA 12.8 does not know `sm_120` and refuses to compile for it.**

That failure is nasty because every cheap check passes first:

| check | on a mismatched 5090 |
|---|---|
| `nvidia-smi` | works, shows the card |
| `import openmm` | works |
| `Platform.getPlatformByName("CUDA")` | **succeeds** — the platform is registered either way |
| first `Context(...)` | **dies here**, minutes into a run, after system building and minimisation |

So `md_validation_4070/environment.yml`'s `cudatoolkit  # let conda match` —
correct on a 4070 — can hand you an environment that looks healthy and cannot
run. `environment_5090.yml` puts a hard floor at `cuda-version>=12.8`, and
`preflight_5090.py` moves the discovery to the front by **building a CUDA
context and stepping it** rather than asking whether the platform exists.

---

## 0. One-time setup

You were sent **`pcna_md_5090_bundle.tar.gz`**. It is self-contained: the whole
MD pipeline, not a patch on top of a repository you do not have. You do not
need to clone anything, and you do not need access to any git remote.

```bash
tar -xzf pcna_md_5090_bundle.tar.gz
```

```bash
cd pcna_md_5090
```

That directory is now the root the scripts expect. Everything below is run
from there, and every path in this file is relative to it.

The structures are **downloaded from RCSB on first use** (8GLA and the apo
PDB), so the bundle carries no large data and the machine needs outbound
network once, at the start of the first real stage.

```bash
conda env create -f md_validation_5090/environment_5090.yml
```

```bash
conda activate pcna-md-5090
```

`tmux` is required — every stage runs inside it so an SSH drop does not kill a
100 ns run:

```bash
sudo apt-get update && sudo apt-get install -y tmux
```

---

## 1. Preflight — do this first, it costs nothing

```bash
./md_validation_5090/run_5090.sh preflight
```

No simulation of this study runs. It checks the driver, the card's compute
capability, the VRAM, nvrtc's version, the Python dependencies, tmux, and then
the check that actually matters: it builds a periodic PME system, compiles
kernels for **this** GPU, steps it, and confirms the energy is finite and the
context really came up on CUDA.

It ends in `PREFLIGHT PASSED` or `PREFLIGHT FAILED` with the fix printed under
each failure. **If it fails, stop.** Every FAIL line says what to run.

The most likely failure, and its fix:

```bash
conda install -c conda-forge "cuda-version>=12.8" "openmm>=8.2"
```

It also prints a synthetic ns/day. **Do not quote that number** — it is a
proxy on a made-up system, there so you can tell "this GPU works" from "this
GPU works and is fast". The real number comes from step 3.

---

## 2. Smoke — 0.1 ns, minutes

```bash
./md_validation_5090/run_5090.sh smoke
```

Runs the real system, briefly, in tmux. Its job is to prove the whole chain
works end to end on real inputs. Watch it or detach:

```bash
./md_validation_5090/run_5090.sh attach      # Ctrl-b then d to detach
```

```bash
./md_validation_5090/run_5090.sh status
```

---

## 3. Benchmark — the number that decides everything

```bash
./md_validation_5090/run_5090.sh benchmark
```

This is the **real** ns/day, on the real solvated system, under the frozen
protocol. Multiply it out before committing to production:

**Production is 6 × 100 ns = 600 ns total.**

| if benchmark says | 600 ns takes about |
|---|---|
| 100 ns/day | 6 days |
| 200 ns/day | 3 days |
| 300 ns/day | 2 days |
| 500 ns/day | 1.2 days |

Also check disk before you start:

```bash
./md_validation_5090/run_5090.sh estimates
```

```bash
df -h .
```

If the machine is not available for that long, say so now. The stages are
resumable — re-running the same command picks up from the last checkpoint —
but an abandoned run still burns the hours it ran.

---

## 4. Control-5 — 3 × 5 ns

```bash
./md_validation_5090/run_5090.sh control5
```

Control-first validation. **Production will refuse to start without it**, and
Gate 6 reads its result. Not optional and not reorderable.

---

## 5. Production — 6 × 100 ns, gated

```bash
./md_validation_5090/run_5090.sh production
```

It runs the production gate, prints the wall-clock and disk warnings, and then
asks you to type the word `production` to confirm. Control (8GLA) runs first,
then the candidate, then the analyzer — chained, so the analysis only happens
if both completed.

### The gate will refuse at first, and one refusal is not yours to fix

`scripts/md_readiness_gate.py` is fail-closed: it checks fourteen documents, the
frozen protocol hash, the pocket definition, the structure validation, and the
results of the earlier stages. It was run against this bundle before it was
sent to you, with nothing yet executed, and it refused for exactly four
reasons:

| refusal | who clears it |
|---|---|
| control smoke `DONE.json` missing | **you**, by running step 2 (`smoke`) |
| trajectory analysis summary missing | **you**, by running step 6 (`analyze`) |
| control interpretability report missing | **you**, by running step 4 (`control5`) |
| **human Gate-6 approval not recorded** | **not you** — see below |

The last one is a record of a human decision, not a computation. The gate looks
for the words *gate 6* and *approved* in `research_os_memory/HUMAN_DECISIONS.md`,
and that file does not contain them. **Do not write them in.** The entry has to
be made by the project's authors, deliberately, and this is flagged to them in
the handoff — if it has not appeared by the time you reach production, ask
rather than edit. Everything up to and including `control5` and `analyze` runs
without it, so you are never blocked from doing the work; only the final 600 ns
commitment is.

A gate that refuses for a reason you cannot clear is working correctly. It is
the difference between "the pipeline is broken" and "a person still has to say
yes".

---

## 6. Send back the small bundle, not the trajectories

```bash
./md_validation_5090/run_5090.sh analyze
```

```bash
./md_validation_5090/run_5090.sh bundle
```

`bundle` makes a compact `.tar.gz` of **derived results only**. The `.dcd`
trajectories are tens of GB and stay on your machine — only the bundle is
meant to travel.

---

## If something goes wrong

```bash
./md_validation_5090/run_5090.sh status
```

- **A replicate says FAILED with `required platform CUDA but simulation is
  using CPU`** — that guard is working as designed. `run_md.py` refuses to
  quietly run on CPU, because 600 ns on CPU is months. Re-run the preflight;
  something about CUDA changed.
- **An nvrtc or `sm_120` error mid-run** — the CUDA-12.8 floor was not
  actually met. `conda list | grep -E "cuda-version|openmm"` and compare
  against `environment_5090.yml`.
- **Out of memory** — check nothing else is on the card: `nvidia-smi`.
- **Resuming** — re-run the exact same command. Checkpointing is built in;
  the run audits its own resume.
- **`./md.sh precheck` complains it cannot find `tests/`** — expected and
  harmless. `precheck` ends by running the research repository's own unit tests,
  and this bundle deliberately does not carry them (they test the machine
  learning model, not the MD). The line is guarded with `|| true`, so it prints
  an error and continues. Everything above it in the precheck output is real.
- **The gate says the worktree is dirty when it is not** — only happens if you
  moved these files out of the unpacked directory and into some other git
  repository, or deleted the bundle's own `.git`. The gate records provenance
  with `git rev-parse HEAD`, and when that command fails it treats the error
  text as a dirty worktree and blocks production with a misleading reason. The
  bundle ships as its own committed repository so that check means something;
  keep it intact, and commit anything you change.

### The one override, and why you should not use it

```bash
PCNA_MD_SKIP_PREFLIGHT=1 ./md_validation_5090/run_5090.sh smoke
```

It bypasses the gate. The gate exists because the Blackwell failure mode is
invisible until a context is built, so skipping it means finding out after the
expensive part has already started.

---

## What has and has not been tested

Stated plainly, because you are the one whose hardware finds out:

**Tested on the machine these files were written on** (Windows, no NVIDIA GPU,
OpenMM 8.5.1 CPU-only build):

- `preflight_5090.py` runs, diagnoses a GPU-less machine correctly, and exits 1.
- Its synthetic PME system builds, is charge-neutral, and steps to **finite**
  energies at 1k/5k/20k atoms. The first version used random positions,
  overlapped particles, and produced NaN energies **without raising** — so it
  would have reported "kernels work" while timing a broken system. Fixed to a
  lattice, and the finite-energy check is now an assertion rather than an
  assumption.
- `run_5090.sh` parses, prints usage with no arguments, and **refuses to start
  MD when preflight fails** — verified, including that a hand-forged
  `PASSED` stamp is re-checked and still refused.
- the bundle is complete enough to reach the production gate: the gate was
  executed inside it and produced the four refusals listed in step 5, and no
  others — in particular no missing document, no missing pocket definition and
  no protocol-hash mismatch. `FROZEN_MD_ANALYSIS_PROTOCOL.json` hashes to
  `c6ddd0fd...1f2df6` here, the same value recorded in the original package, so
  the analysis protocol crossed the copy unchanged.

**Not tested, because it cannot be here:**

- that `cuda-version>=12.8` resolves to a working OpenMM CUDA build on your
  machine. Conda solves differently per platform and per channel state.
- any actual `sm_120` kernel compilation. The claim that CUDA 12.8 is the
  floor for Blackwell is from the CUDA release history, not from a run on this
  hardware — which is the entire reason the preflight **measures** it instead
  of trusting it. If 12.8 turns out not to be enough, the preflight will tell
  you so in its own words rather than failing obscurely later.
- throughput. Every ns/day figure above is an illustration, not a measurement.
  Step 3 is the measurement.
