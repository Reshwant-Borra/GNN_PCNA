#!/usr/bin/env python3
"""Prove an RTX 5090 will actually run this MD, before committing 600 ns to it.

WHY THIS EXISTS, AND WHY IT IS NOT JUST `nvidia-smi`
----------------------------------------------------
The 5090 is Blackwell: compute capability **12.0**, `sm_120`. OpenMM does not
ship precompiled kernels for every architecture -- its CUDA platform compiles
them at run time with **nvrtc**, for the architecture it detects. An nvrtc
from CUDA 12.0-12.6 does not know `sm_120` and refuses to compile for it.

That failure does NOT look like a missing GPU, which is what makes it worth a
dedicated check:

  * `nvidia-smi` works and shows the card.
  * `openmm` imports.
  * `Platform.getPlatformByName("CUDA")` **succeeds** -- the platform is
    registered regardless of whether its kernels can be built.
  * the error arrives later, when a `Context` is first constructed and the
    kernels are compiled.

In `run_md.py` the platform lookup is inside a `try` (line ~1034) but
`Simulation(...)` is not (line ~1047), so on a toolkit-mismatched 5090 the
first thing the operator sees is an nvrtc traceback several minutes into a
run, after system building and minimisation. This script moves that discovery
to the front and names the cause.

WHAT IT DOES NOT DO
-------------------
It changes no scientific parameter and reads no trajectory. It builds a
**synthetic** periodic PME system purely to force kernel compilation and to
time it. The ns/day it reports is therefore a PROXY, not this study's
throughput -- the real number comes from `./md.sh benchmark`, which runs the
actual solvated system under the frozen protocol. The proxy is here so you
know whether to bother, not so you can quote it.

USAGE
-----
    python preflight_5090.py                 # full check, synthetic benchmark
    python preflight_5090.py --no-benchmark  # capability checks only, seconds
    python preflight_5090.py --atoms 100000  # proxy closer to a big system
    python preflight_5090.py --json out.json # machine-readable result

Exit codes: 0 all required checks pass; 1 a required check failed (the reason
is printed, with the fix); 2 could not run at all (no openmm, etc.).
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

# RTX 5090 = GB202 = compute capability 12.0. nvrtc must be able to target it.
BLACKWELL_CC = (12, 0)
MIN_CUDA_FOR_SM120 = (12, 8)

RESULTS: list[dict] = []
_FAILED: list[str] = []


def record(name: str, ok: bool | None, detail: str, *, required: bool = True,
           fix: str = "") -> None:
    """One line per check. `ok=None` means measured-but-not-a-pass-or-fail."""
    RESULTS.append({"check": name, "ok": ok, "required": required,
                    "detail": detail, "fix": fix})
    if ok is None:
        mark = "    "
    elif ok:
        mark = " ok "
    else:
        mark = "FAIL" if required else "warn"
    print(f"[{mark}] {name}: {detail}")
    if fix and ok is False:
        for line in fix.strip().splitlines():
            print(f"       {line}")
    if ok is False and required:
        _FAILED.append(name)


# ---------------------------------------------------------------------------
# 1. the card
# ---------------------------------------------------------------------------

def check_smi() -> dict:
    info: dict = {}
    smi = shutil.which("nvidia-smi")
    if not smi:
        record("nvidia-smi on PATH", False, "not found",
               fix="Install the NVIDIA driver. Without it there is no CUDA at all.")
        return info
    try:
        out = subprocess.run(
            [smi, "--query-gpu=name,driver_version,memory.total,compute_cap",
             "--format=csv,noheader"],
            capture_output=True, text=True, timeout=60, check=True).stdout.strip()
    except Exception as exc:                                   # pragma: no cover
        record("nvidia-smi query", False, f"failed: {exc}")
        return info

    gpus = [ln.strip() for ln in out.splitlines() if ln.strip()]
    info["gpus"] = gpus
    record("GPU(s) visible", True, f"{len(gpus)} -> " + " | ".join(gpus))

    first = [f.strip() for f in gpus[0].split(",")]
    name = first[0]
    info["name"] = name
    info["driver"] = first[1] if len(first) > 1 else ""
    try:
        info["vram_mib"] = int(str(first[2]).split()[0])
    except Exception:
        info["vram_mib"] = None

    cc_raw = first[3] if len(first) > 3 else ""
    try:
        major, minor = (int(x) for x in cc_raw.split("."))
        info["compute_capability"] = [major, minor]
    except Exception:
        # Older nvidia-smi has no compute_cap field; not fatal, OpenMM will
        # still be tested directly below, which is the check that matters.
        record("compute capability", None,
               f"nvidia-smi did not report it ({cc_raw!r}); "
               "relying on the OpenMM context test below", required=False)
        return info

    if (major, minor) >= BLACKWELL_CC:
        record("compute capability", True,
               f"{major}.{minor} (Blackwell or newer; sm_{major}{minor})")
        info["needs_cuda_128"] = True
    else:
        record("compute capability", None,
               f"{major}.{minor} -- this is NOT a Blackwell card. The 5090 "
               "reports 12.0. Nothing here is wrong, but the CUDA 12.8 "
               "requirement below does not apply to this GPU",
               required=False)
        info["needs_cuda_128"] = False

    if info["vram_mib"]:
        gib = info["vram_mib"] / 1024.0
        record("VRAM", True, f"{gib:.1f} GiB"
               + ("  (>=24 GiB: control and candidate can share the card, "
                  "see run_5090.sh --concurrent)" if gib >= 24 else
                  "  (<24 GiB: run stages sequentially)"))
    return info


# ---------------------------------------------------------------------------
# 2. the toolkit OpenMM will compile with
# ---------------------------------------------------------------------------

def check_cuda_runtime(gpu: dict) -> dict:
    info: dict = {}
    ver: tuple[int, int] | None = None

    # nvrtc is what actually compiles OpenMM's kernels, so ask it, not nvcc.
    try:
        import ctypes
        import ctypes.util

        lib = None
        for cand in ("nvrtc64_120_0.dll", "nvrtc64_121_0.dll",
                     "libnvrtc.so", "libnvrtc.so.12"):
            try:
                lib = ctypes.CDLL(cand)
                break
            except OSError:
                continue
        if lib is None and (found := ctypes.util.find_library("nvrtc")):
            lib = ctypes.CDLL(found)
        if lib is not None:
            major = ctypes.c_int()
            minor = ctypes.c_int()
            if lib.nvrtcVersion(ctypes.byref(major), ctypes.byref(minor)) == 0:
                ver = (major.value, minor.value)
                info["nvrtc_version"] = f"{ver[0]}.{ver[1]}"
    except Exception:
        pass

    if ver is None:
        record("nvrtc version", None,
               "could not be read directly; the context test below is the "
               "authoritative check", required=False)
        return info

    need = gpu.get("needs_cuda_128", False)
    if not need:
        record("nvrtc version", None, f"CUDA {ver[0]}.{ver[1]}", required=False)
    elif ver >= MIN_CUDA_FOR_SM120:
        record("nvrtc version", True,
               f"CUDA {ver[0]}.{ver[1]} >= 12.8, so it can target sm_120")
    else:
        record(
            "nvrtc version", False,
            f"CUDA {ver[0]}.{ver[1]} -- too old to compile for sm_120 "
            "(Blackwell needs 12.8+)",
            fix="conda activate pcna-md-5090 && conda install -c conda-forge "
                "'cuda-version>=12.8' 'openmm>=8.2'\n"
                "Then re-run this script. If conda will not move, create the "
                "environment fresh from environment_5090.yml.")
    return info


# ---------------------------------------------------------------------------
# 3. OpenMM itself
# ---------------------------------------------------------------------------

def check_openmm() -> dict:
    info: dict = {}
    try:
        import openmm as mm
    except Exception as exc:
        record("import openmm", False, f"{exc}",
               fix="conda env create -f environment_5090.yml && "
                   "conda activate pcna-md-5090")
        return info

    info["openmm_version"] = mm.version.version
    names = [mm.Platform.getPlatform(i).getName()
             for i in range(mm.Platform.getNumPlatforms())]
    info["platforms"] = names
    record("openmm", True, f"version {mm.version.version}")
    record("platforms registered", True, ", ".join(names))

    if "CUDA" not in names:
        record("CUDA platform registered", False,
               "OpenMM has no CUDA platform, so this is a CPU-only build",
               fix="You have the CPU build. Install the CUDA build:\n"
                   "  conda install -c conda-forge 'openmm>=8.2=*cuda*' "
                   "'cuda-version>=12.8'")
    else:
        record("CUDA platform registered", True,
               "present -- NOTE: this says nothing about whether its kernels "
               "will build for this card; see the context test")
    return info


# ---------------------------------------------------------------------------
# 4. the decisive test: build a context and step it
# ---------------------------------------------------------------------------

def _synthetic_system(n_atoms: int):
    """A neutral periodic PME box. Exercises the kernels the real run uses.

    Deliberately NOT this study's system: no force field, no structure, no
    scientific meaning. Its only jobs are to force nvrtc to compile for this
    GPU's architecture and to give a rough throughput number.
    """
    import openmm as mm
    from openmm import unit

    n_atoms = max(2, n_atoms - (n_atoms % 2))        # keep it charge-neutral
    density = 33.4                                    # ~water, atoms/nm^3
    side = (n_atoms / density) ** (1.0 / 3.0)
    system = mm.System()
    system.setDefaultPeriodicBoxVectors(
        mm.Vec3(side, 0, 0) * unit.nanometer,
        mm.Vec3(0, side, 0) * unit.nanometer,
        mm.Vec3(0, 0, side) * unit.nanometer)

    nb = mm.NonbondedForce()
    nb.setNonbondedMethod(mm.NonbondedForce.PME)
    nb.setCutoffDistance(1.0 * unit.nanometer)
    nb.setEwaldErrorTolerance(5e-4)
    for i in range(n_atoms):
        system.addParticle(16.0 * unit.amu)
        nb.addParticle((0.4 if i % 2 == 0 else -0.4) * unit.elementary_charge,
                       0.315 * unit.nanometer, 0.636 * unit.kilojoule_per_mole)
    system.addForce(nb)

    # LATTICE, not uniform random. Random placement overlaps particles, the
    # Lennard-Jones energy goes infinite and the state is NaN -- and OpenMM
    # does NOT raise: the context steps happily, so the compile test would
    # report success while the benchmark timed a garbage system. Measured on
    # CPU before this was changed: 1000 and 5000 atoms both gave non-finite
    # energies. A lattice with a small jitter cannot overlap.
    import numpy as np

    per_side = int(np.ceil(n_atoms ** (1.0 / 3.0)))
    spacing = side / per_side
    grid = np.stack(np.meshgrid(*([np.arange(per_side)] * 3), indexing="ij"),
                    axis=-1).reshape(-1, 3)[:n_atoms] * spacing
    rng = np.random.default_rng(0)
    grid += rng.uniform(-0.02, 0.02, size=grid.shape) * spacing
    positions = grid * unit.nanometer
    return system, positions, n_atoms, side


def check_context(n_atoms: int, benchmark: bool, bench_seconds: float) -> dict:
    """Construct a CUDA context and run it. This is the check that counts."""
    info: dict = {}
    try:
        import openmm as mm
        from openmm import unit
    except Exception:
        return info
    if "CUDA" not in [mm.Platform.getPlatform(i).getName()
                      for i in range(mm.Platform.getNumPlatforms())]:
        record("CUDA context builds and steps", False,
               "skipped: no CUDA platform to test")
        return info

    try:
        system, positions, n_atoms, side = _synthetic_system(n_atoms)
    except Exception as exc:
        record("synthetic test system", False, f"could not build: {exc}")
        return info
    info["synthetic_atoms"] = n_atoms
    info["synthetic_box_nm"] = round(side, 2)

    dt_fs = 2.0
    integrator = mm.LangevinMiddleIntegrator(
        300 * unit.kelvin, 1.0 / unit.picosecond, dt_fs * unit.femtoseconds)
    props = {"Precision": "mixed"}
    if (dev := os.environ.get("OPENMM_CUDA_DEVICE_INDEX")):
        props["DeviceIndex"] = str(dev)

    t0 = time.perf_counter()
    try:
        context = mm.Context(system, integrator,
                             mm.Platform.getPlatformByName("CUDA"), props)
        context.setPositions(positions)
        context.getState(getEnergy=True)          # forces kernel compilation
        context.getIntegrator().step(20)          # and actually runs them
    except Exception as exc:
        msg = str(exc)
        blackwell = any(tok in msg.lower() for tok in
                        ("sm_120", "compute_120", "nvrtc", "unsupported gpu",
                         "invalid device function", "no kernel image"))
        record(
            "CUDA context builds and steps", False,
            "the CUDA platform is registered but a context could not be "
            f"built and run: {msg[:400]}",
            fix=("This is the Blackwell/nvrtc mismatch this script exists to "
                 "catch: OpenMM's kernels cannot be compiled for sm_120 by "
                 "the CUDA version in this environment.\n"
                 "  conda install -c conda-forge 'cuda-version>=12.8' "
                 "'openmm>=8.2'\n"
                 "then re-run. Do NOT work around it with --platform CPU: "
                 "600 ns on CPU is months, and run_md.py will refuse it "
                 "anyway under --require-platform."
                 if blackwell else
                 "Read the message above. If it mentions memory, close other "
                 "GPU processes; if it mentions the driver, update it."))
        info["context_ok"] = False
        return info

    # The kernels ran; did they COMPUTE anything? A NaN state means the test
    # system is unusable, so the throughput below would be meaningless and
    # the "kernels build" conclusion would rest on nothing being raised.
    import math

    energy = context.getState(getEnergy=True).getPotentialEnergy()
    e_kj = energy.value_in_unit(unit.kilojoule_per_mole)
    if not math.isfinite(e_kj):
        record("CUDA context builds and steps", False,
               "kernels ran but the potential energy is "
               f"{e_kj} -- the test system is numerically broken, so this "
               "says nothing about the GPU",
               fix="This is a bug in this preflight, not in your machine or "
                   "your environment. Report it; do not infer anything about "
                   "the GPU from it.")
        info["context_ok"] = False
        info["synthetic_energy_kj_per_mol"] = str(e_kj)
        return info
    info["synthetic_energy_kj_per_mol"] = round(e_kj, 1)

    realised = context.getPlatform().getName()
    info["platform_realised"] = realised
    info["compile_and_first_steps_s"] = round(time.perf_counter() - t0, 1)
    if realised != "CUDA":
        record("CUDA context builds and steps", False,
               f"context came up on {realised!r}, not CUDA")
        info["context_ok"] = False
        return info

    record("CUDA context builds and steps", True,
           f"{n_atoms} atoms, PME, mixed precision, compiled and stepped in "
           f"{info['compile_and_first_steps_s']} s, finite energy "
           f"{e_kj:,.0f} kJ/mol -- kernels DO build and compute on this card")
    info["context_ok"] = True

    if not benchmark:
        del context
        return info

    # throughput: step until bench_seconds have elapsed
    integrator.step(100)                                     # warm up
    n, t0 = 0, time.perf_counter()
    while time.perf_counter() - t0 < bench_seconds:
        integrator.step(200)
        n += 200
    elapsed = time.perf_counter() - t0
    ns = n * dt_fs * 1e-6
    ns_per_day = ns / elapsed * 86400.0
    info["synthetic_ns_per_day"] = round(ns_per_day, 1)
    record("synthetic throughput", None,
           f"{ns_per_day:,.0f} ns/day at {n_atoms} atoms and dt={dt_fs} fs "
           "(PROXY ONLY -- not this study's system)", required=False)

    if ns_per_day > 0:
        print()
        print("    Projected wall clock IF the real system ran at this proxy "
              "rate")
        print("    (it will not -- a real solvated system with constraints "
              "and HMR differs;")
        print("     run `./md.sh benchmark` for the number that counts):")
        for label, total_ns in (("smoke, 0.1 ns x 1", 0.1),
                                ("control-5, 5 ns x 3", 15.0),
                                ("production, 100 ns x 6", 600.0)):
            hours = total_ns / ns_per_day * 24.0
            shown = (f"{hours * 60:.0f} min" if hours < 1
                     else f"{hours:.1f} h" if hours < 48
                     else f"{hours / 24:.1f} days")
            print(f"      {label:<24} {shown}")
    del context
    return info


# ---------------------------------------------------------------------------

def check_scientific_deps() -> dict:
    """The analyzer and system builder need these; absence is a hard stop."""
    info: dict = {}
    missing = []
    for mod in ("gemmi", "mdtraj", "pdbfixer", "numpy", "pandas", "scipy",
                "matplotlib"):
        try:
            __import__(mod)
        except Exception:
            missing.append(mod)
    info["missing"] = missing
    if missing:
        record("scientific dependencies", False,
               "missing: " + ", ".join(missing),
               fix="conda env create -f environment_5090.yml && "
                   "conda activate pcna-md-5090")
    else:
        record("scientific dependencies", True,
               "gemmi, mdtraj, pdbfixer, numpy, pandas, scipy, matplotlib")
    return info


def check_tmux() -> None:
    if shutil.which("tmux"):
        record("tmux", True, "present (md.sh refuses to run MD without it)")
    else:
        record("tmux", False, "not found",
               fix="sudo apt-get install -y tmux   # or: brew install tmux\n"
                   "md.sh launches every stage inside tmux so an SSH drop "
                   "does not kill a 100 ns run.")


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--atoms", type=int, default=50_000,
                    help="synthetic benchmark size (default 50000)")
    ap.add_argument("--no-benchmark", action="store_true",
                    help="capability checks only; skip the timing loop")
    ap.add_argument("--bench-seconds", type=float, default=15.0,
                    help="how long to time for (default 15 s)")
    ap.add_argument("--json", type=Path, default=None,
                    help="also write the result here")
    args = ap.parse_args()

    print("=" * 72)
    print("RTX 5090 preflight for the PCNA MD validation")
    print("No simulation of this study is run. No scientific parameter is "
          "read or changed.")
    print("=" * 72)
    print(f"host: {platform.platform()}")
    print(f"python: {sys.version.split()[0]}  ({sys.executable})")
    print()

    out: dict = {"host": platform.platform(),
                 "python": sys.version.split()[0]}
    out["gpu"] = gpu = check_smi()
    out["cuda"] = check_cuda_runtime(gpu)
    out["openmm"] = check_openmm()
    out["deps"] = check_scientific_deps()
    check_tmux()
    print()
    out["context"] = check_context(args.atoms, not args.no_benchmark,
                                   args.bench_seconds)

    print()
    print("=" * 72)
    if _FAILED:
        print(f"PREFLIGHT FAILED -- {len(_FAILED)} required check(s): "
              + ", ".join(_FAILED))
        print("Fix the items marked FAIL above, then re-run. Do not start a "
              "production run until this passes.")
        verdict = "FAILED"
        code = 1
    else:
        print("PREFLIGHT PASSED. This machine can compile and run OpenMM "
              "CUDA kernels on this GPU.")
        print("Next: ./md.sh precheck, then ./md.sh smoke, then "
              "./md.sh benchmark for the REAL throughput.")
        verdict = "PASSED"
        code = 0
    print("=" * 72)

    out["verdict"] = verdict
    out["failed_checks"] = list(_FAILED)
    out["checks"] = RESULTS
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(out, indent=2), encoding="utf-8")
        print(f"wrote {args.json}")
    return code


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:                                 # pragma: no cover
        raise SystemExit(130)
