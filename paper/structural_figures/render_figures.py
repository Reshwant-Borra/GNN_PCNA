"""Render the structural paper figures (PyMOL ray-tracing + matplotlib composition).

Inputs come from prep_structures.py (run that first). Outputs go to paper/figures/structural/.

    python paper/structural_figures/render_figures.py            # all figures
    python paper/structural_figures/render_figures.py fig1 fig3  # a subset

Needs open-source PyMOL (`pip install pymol-open-source-whl`). The PyMOL wheel is built
against NumPy 1.x, so coordinates are read with iterate_state, never cmd.get_coords.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Patch
from PIL import Image
from pymol import cmd, stored

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
PREP = HERE / "_prepared"
RENDERS = HERE / "_renders"
OUT = REPO / "paper" / "figures" / "structural"
CONSENSUS = json.loads((REPO / "md_validation_4070/pockets/final_consensus_1w60_20260815.json").read_text())
AOH = json.loads((REPO / "md_validation_4070/pockets/aoh1996.json").read_text())
META = json.loads((PREP / "prep_meta.json").read_text())

CORE = [r["resid"] for r in CONSENSUS["core_3of3"]]
FRINGE2 = [r["resid"] for r in CONSENSUS["fringe_2of3"]]
FRINGE1 = [r["resid"] for r in CONSENSUS["uncertain_fringe_1of3"]]
CONS = sorted(CORE + FRINGE2)  # the >=2/3-seed consensus region
AOH_RES = AOH["pocket_residues_resseq"]
MD_WINDOWS = [(239, 243), (28, 32), (206, 210)]
MD_REFERENCE = (118, 122)

# Palette: Okabe-Ito accents (as in the existing paper figures) on pale protomer tints.
HEX = {
    "protA": "#EAE4DA", "protB": "#D9E0D4", "protC": "#DEDAE4",
    "cand": "#0072B2", "cand_pale": "#9EC4E2",
    "s3": "#004B7F", "s2": "#3C95D3", "s1": "#B4D5EE",
    "aoh": "#009E73", "aoh_pale": "#9ED8C4", "lig": "#D55E00",
    "ref": "#E69F00", "surf": "#F1EEE8",
}
INK = "#1F1F1F"
MUTED = "#6B6B6B"
AA1 = {"ALA": "A", "ARG": "R", "ASN": "N", "ASP": "D", "CYS": "C", "GLN": "Q", "GLU": "E",
       "GLY": "G", "HIS": "H", "ILE": "I", "LEU": "L", "LYS": "K", "MET": "M", "PHE": "F",
       "PRO": "P", "SER": "S", "THR": "T", "TRP": "W", "TYR": "Y", "VAL": "V", "HID": "H",
       "HIE": "H", "HIP": "H", "CYX": "C"}

plt.rcParams.update({
    "font.family": "serif", "font.size": 9, "axes.linewidth": 0.8,
    "savefig.dpi": 300, "figure.dpi": 100,
})
HALO = [pe.withStroke(linewidth=2.6, foreground="white")]


# ----------------------------------------------------------------------------- PyMOL helpers
def resi(nums) -> str:
    return "resi " + "+".join(str(n) for n in nums)


def coords(sel: str) -> np.ndarray:
    stored.c = []
    cmd.iterate_state(1, sel, "stored.c.append((x, y, z))")
    return np.array(stored.c, dtype=float).reshape(-1, 3)


def resname(sel: str) -> str:
    stored.r = []
    cmd.iterate(sel + " and name CA", "stored.r.append(resn)")
    return stored.r[0] if stored.r else "UNK"


def reset_scene() -> None:
    cmd.reinitialize()
    cmd.bg_color("white")
    settings = dict(
        ray_opaque_background=1, orthoscopic=1, antialias=2, ray_trace_mode=1,
        ray_trace_gain=0.006, cartoon_fancy_helices=1, cartoon_side_chain_helper=1,
        specular=0.08, ambient=0.5, direct=0.55, reflect=0.25, ray_shadows=0, depth_cue=0,
        stick_radius=0.22, surface_quality=1, transparency_mode=1, field_of_view=20,
        cartoon_loop_radius=0.25, cartoon_oval_width=0.22,
    )
    for k, v in settings.items():
        cmd.set(k, v)
    for name, hx in HEX.items():
        cmd.set_color(name, [int(hx[i:i + 2], 16) / 255 for i in (1, 3, 5)])


def protomer_colors(obj: str) -> None:
    for ch, col in zip("ABC", ("protA", "protB", "protC")):
        cmd.color(col, f"{obj} and chain {ch}")


def camera(center, toward_viewer, up=(0, 1, 0), dist=120.0, slab=80.0) -> None:
    """Look at `center` from direction `toward_viewer` (canonical-frame vector)."""
    z = np.asarray(toward_viewer, float)
    z /= np.linalg.norm(z)
    x = np.cross(np.asarray(up, float), z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    rc = np.vstack([x, y, z])  # model -> camera rotation (rows = camera axes)
    cmd.set_view(list(rc.T.flatten()) + [0, 0, -dist] + list(np.asarray(center, float))
                 + [dist - slab, dist + slab, 1])


def fit_front(sel: str, margin: float = 10.0) -> np.ndarray:
    """Front-face camera (identity rotation) framing `sel` by its bounding box."""
    xyz = coords(sel)
    lo, hi = xyz.min(0), xyz.max(0)
    centre = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, xyz[:, 2].mean()])
    half = max(hi[0] - lo[0], hi[1] - lo[1]) / 2 + margin
    camera(centre, (0, 0, 1), dist=half / math.tan(math.radians(10)), slab=90)
    return centre


def project(xyz: np.ndarray, w: int, h: int) -> np.ndarray:
    """Canonical coordinates -> pixel (x, y) in a w x h orthoscopic render."""
    v = cmd.get_view()
    rot = np.array(v[:9]).reshape(3, 3)
    cam = np.array(v[9:12])
    org = np.array(v[12:15])
    half = -cam[2] * math.tan(math.radians(float(cmd.get("field_of_view")) / 2))
    c = (np.atleast_2d(xyz) - org) @ rot + cam
    return np.column_stack([w / 2 + c[:, 0] / half * h / 2, h / 2 - c[:, 1] / half * h / 2])


def ray(name: str, w: int, h: int) -> Path:
    RENDERS.mkdir(parents=True, exist_ok=True)
    out = RENDERS / f"{name}.png"
    cmd.png(str(out), width=w, height=h, ray=1)
    return out


def anchor(obj: str, chain: str, r: int) -> np.ndarray:
    """Label anchor: side-chain centroid, CA for Gly/Ala."""
    sc = coords(f"{obj} and chain {chain} and resi {r} and not name N+C+O+CA and not elem H")
    return sc.mean(0) if len(sc) else coords(f"{obj} and chain {chain} and resi {r} and name CA")[0]


def place_labels(anchors_px: np.ndarray, w: int, h: int, push: float = 70.0,
                 box=(70, 30), iters: int = 400) -> np.ndarray:
    """Start each label pushed radially out from the cluster centre, then relax overlaps."""
    c = anchors_px.mean(0)
    d = anchors_px - c
    n = np.linalg.norm(d, axis=1, keepdims=True)
    d = np.where(n < 1e-6, np.array([[0.0, -1.0]]), d / np.maximum(n, 1e-6))
    pos = anchors_px + d * push
    bw, bh = box
    for _ in range(iters):
        moved = False
        for i in range(len(pos)):
            for j in range(i + 1, len(pos)):
                dx, dy = pos[j] - pos[i]
                ox, oy = bw - abs(dx), bh - abs(dy)
                if ox > 0 and oy > 0:
                    moved = True
                    if ox < oy:
                        s = ox / 2 + 0.5
                        pos[i, 0] -= s * np.sign(dx or 1)
                        pos[j, 0] += s * np.sign(dx or 1)
                    else:
                        s = oy / 2 + 0.5
                        pos[i, 1] -= s * np.sign(dy or 1)
                        pos[j, 1] += s * np.sign(dy or 1)
        pos[:, 0] = np.clip(pos[:, 0], bw / 2 + 4, w - bw / 2 - 4)
        pos[:, 1] = np.clip(pos[:, 1], bh / 2 + 4, h - bh / 2 - 4)
        if not moved:
            break
    return pos


def draw_labels(ax, anchors_px, texts, colors, w, h, push=70.0, fontsize=7.5,
                box=(70, 30)) -> None:
    pos = place_labels(np.asarray(anchors_px, float), w, h, push=push, box=box)
    for (ax_, ay_), (lx, ly), t, col in zip(anchors_px, pos, texts, colors):
        ax.add_line(Line2D([ax_, lx], [ay_, ly], lw=0.6, color=MUTED, zorder=3))
        ax.text(lx, ly, t, ha="center", va="center", fontsize=fontsize, color=col,
                fontweight="bold", path_effects=HALO, zorder=4)


def content_box(im: Image.Image, pad: int = 20) -> tuple[int, int, int, int]:
    """Bounding box of non-white pixels, padded."""
    g = np.asarray(im.convert("L"))
    ys, xs = np.nonzero(g < 250)
    return (max(xs.min() - pad, 0), max(ys.min() - pad, 0),
            min(xs.max() + pad, im.width), min(ys.max() + pad, im.height))


def show_png(ax, png: Path, trim: bool = False) -> tuple[int, int]:
    """Show a render in pixel coordinates (so projected label positions stay valid).
    trim=True limits the view to the non-white content."""
    im = Image.open(png)
    ax.imshow(im)
    x0, y0, x1, y1 = content_box(im) if trim else (0, 0, im.width, im.height)
    ax.set_xlim(x0, x1)
    ax.set_ylim(y1, y0)
    ax.axis("off")
    return im.width, im.height


def panel_letter(ax, letter: str, x=0.0, y=1.0) -> None:
    ax.text(x, y, letter, transform=ax.transAxes, fontsize=12, fontweight="bold",
            va="top", ha="left", color=INK)


def save(fig, name: str) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"{name}.png"
    fig.savefig(out, dpi=300, bbox_inches="tight", pad_inches=0.04, facecolor="white")
    plt.close(fig)
    print(f"[out] {out.relative_to(REPO)}")
    return out


def site_normal(sel: str, radius: float = 16.0) -> tuple[np.ndarray, np.ndarray]:
    site = coords(sel).mean(0)
    near = coords(f"(all within {radius} of ({sel})) and not elem H")
    n = site - near.mean(0)
    return site, n / np.linalg.norm(n)


# ----------------------------------------------------------------------------- figure 1
def fig1_pcna_1w60() -> None:
    reset_scene()
    cmd.load(str(PREP / "1w60_trimer.pdb"), "apo")
    cmd.hide("everything")
    cmd.show("cartoon", "apo")
    protomer_colors("apo")
    cmd.color("cand_pale", f"apo and chain B+C and {resi(CONS)}")
    cmd.color("cand", f"apo and chain A and {resi(CONS)}")
    cmd.show("sticks", f"apo and chain A and {resi(CONS)} and not name N+C+O and not elem H")
    cmd.color("cand", f"apo and chain A and {resi(CONS)} and elem C")

    # (a) whole trimer, front face
    W = H = 1800
    ring = coords("apo and name CA")
    centre3 = fit_front("apo and name CA", margin=13)
    png_a = ray("fig1a_trimer", W, H)
    centre_px = project(centre3, W, H)[0]
    ring_px = project(ring, W, H)
    r_out = np.linalg.norm(ring_px - centre_px, axis=1).max()
    chain_lab = {}
    for ch in "ABC":
        u = project(coords(f"apo and chain {ch} and name CA").mean(0), W, H)[0] - centre_px
        chain_lab[ch] = centre_px + u / np.linalg.norm(u) * (r_out + 45)
    idcl_px = project(coords("apo and chain A and resi 121-132 and name CA").mean(0), W, H)[0]

    # (b) zoom on the chain-A site, seen along its outward normal
    site, normal = site_normal(f"apo and chain A and {resi(CONS)}")
    dist_b = 125
    camera(site, normal, dist=dist_b, slab=70)
    Wb = Hb = 1800
    png_b = ray("fig1b_site", Wb, Hb)
    vb = cmd.get_view()
    rb = np.array(vb[:9]).reshape(3, 3)  # columns = camera axes in model space
    half = dist_b * math.tan(math.radians(10))
    frame3 = np.array([site + half * (sx * rb[:, 0] + sy * rb[:, 1])
                       for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    lab_res = [25, 27, 38, 40, 41, 44, 45, 47, 232, 234]
    lab_px = project(np.array([anchor("apo", "A", r) for r in lab_res]), Wb, Hb)
    lab_txt = [f"{AA1[resname(f'apo and chain A and resi {r}')]}{r}" for r in lab_res]
    fit_front("apo and name CA", margin=13)
    frame_px = project(frame3, W, H)

    fig = plt.figure(figsize=(7.2, 3.85))
    ax_a = fig.add_axes([0.0, 0.08, 0.49, 0.9])
    ax_b = fig.add_axes([0.51, 0.08, 0.49, 0.9])
    show_png(ax_a, png_a)
    chain_lab["A"] = np.array([frame_px[:, 0].min() - 120, frame_px[:, 1].min() + 40])
    for ch, q in chain_lab.items():
        ax_a.text(*q, f"PCNA {ch}", ha="center", va="center", fontsize=8, color=MUTED,
                  path_effects=HALO, style="italic")
    ax_a.annotate("IDCL", xy=idcl_px, xytext=[frame_px[:, 0].min() - 120, idcl_px[1] + 130], fontsize=7.5, color=MUTED,
                  ha="center", va="center", path_effects=HALO,
                  arrowprops=dict(arrowstyle="-", lw=0.6, color=MUTED, shrinkA=2, shrinkB=2))
    ax_a.add_patch(plt.Polygon(frame_px, closed=True, fill=False, ls=(0, (3, 2)), lw=0.8, color=INK))
    ax_a.text(*frame_px[2] + [12, 0], "b", fontsize=8, color=INK, va="center")
    show_png(ax_b, png_b)
    draw_labels(ax_b, lab_px, lab_txt, [HEX["cand"]] * len(lab_res), Wb, Hb, push=120,
                fontsize=8, box=(140, 60))
    panel_letter(ax_a, "a")
    panel_letter(ax_b, "b")
    ax_a.text(0.5, -0.02, "1W60 homotrimer, front face", transform=ax_a.transAxes,
              ha="center", va="top", fontsize=8, color=INK)
    ax_b.text(0.5, -0.02, "Candidate site on PCNA A, viewed along the local surface normal",
              transform=ax_b.transAxes, ha="center", va="top", fontsize=8, color=INK)
    handles = [Patch(fc=HEX["cand"], ec="none", label=f"≥2/3-seed consensus region ({len(CONS)} residues)"),
               Patch(fc=HEX["cand_pale"], ec="none", label="Symmetry-equivalent residues, PCNA B and C")]
    fig.legend(handles=handles, loc="lower center", ncol=2, frameon=False, fontsize=7.5,
               bbox_to_anchor=(0.5, -0.04), handlelength=1.4, columnspacing=1.6)
    save(fig, "fig_s1_pcna_1w60_candidate_region")


# ----------------------------------------------------------------------------- figure 2
def fig2_apo_vs_holo() -> None:
    reset_scene()
    cmd.load(str(PREP / "1w60_trimer.pdb"), "apo")
    cmd.load(str(PREP / "8gla_trimer.pdb"), "holo")
    cmd.remove("elem H")
    cmd.hide("everything")
    W = H = 1700

    def style_overview(obj: str) -> None:
        cmd.hide("everything")
        cmd.show("cartoon", obj)
        protomer_colors(obj)
        cmd.color("aoh", f"{obj} and chain A+B and {resi(AOH_RES)}")

    cmd.disable("all")
    cmd.enable("apo")
    style_overview("apo")
    centre = fit_front("apo and name CA", margin=12)
    png_apo = ray("fig2a_apo", W, H)
    centre_px = project(centre, W, H)[0]
    lig_px = {}
    for ch in "AB":
        lig_px[ch] = project(coords(f"holo and chain {ch} and resn ZQZ").mean(0), W, H)[0]

    cmd.disable("all")
    cmd.enable("holo")
    style_overview("holo")
    cmd.show("sticks", "holo and resn ZQZ")
    cmd.color("lig", "holo and resn ZQZ")
    cmd.set("stick_radius", 0.3, "holo and resn ZQZ")
    png_holo = ray("fig2b_holo", W, H)

    # zoom pair: molecular surface of PCNA A around the site, same camera for both
    lig_sel = "holo and chain A and resn ZQZ"
    site, normal = site_normal(f"apo and chain A and {resi(AOH_RES)}")
    lig_c = coords(lig_sel).mean(0)
    Wz = Hz = 1500

    def style_zoom(obj: str) -> None:
        cmd.hide("everything")
        cmd.show("surface", f"{obj} and polymer")
        cmd.color("surf", obj)
        cmd.color("aoh", f"{obj} and chain A and {resi(AOH_RES)}")
        cmd.color("protB", f"{obj} and chain B and polymer")
        cmd.color("protC", f"{obj} and chain C and polymer")

    cmd.disable("all")
    cmd.enable("apo")
    style_zoom("apo")
    cmd.set("ambient_occlusion_mode", 1)
    cmd.set("ambient_occlusion_scale", 12)
    cmd.set("ambient_occlusion_smooth", 10)
    camera(lig_c, normal, dist=105, slab=60)
    png_apo_z = ray("fig2c_apo_site", Wz, Hz)

    cmd.disable("all")
    cmd.enable("holo")
    style_zoom("holo")
    cmd.hide("surface", "holo and resn ZQZ")
    cmd.show("sticks", lig_sel)
    cmd.color("lig", lig_sel)
    cmd.color("blue", f"{lig_sel} and elem N")
    cmd.color("red", f"{lig_sel} and elem O")
    cmd.set("stick_radius", 0.28, lig_sel)
    png_holo_z = ray("fig2d_holo_site", Wz, Hz)

    lab_res = [40, 44, 47, 126, 233, 251]
    lab_apo = project(np.array([anchor("apo", "A", r) for r in lab_res]), Wz, Hz)
    lab_holo = project(np.array([anchor("holo", "A", r) for r in lab_res]), Wz, Hz)
    lab_txt = [f"{AA1[resname(f'apo and chain A and resi {r}')]}{r}" for r in lab_res]

    fig = plt.figure(figsize=(7.2, 7.4))
    axs = [fig.add_axes(r) for r in ([0.03, 0.535, 0.455, 0.445], [0.535, 0.535, 0.455, 0.445],
                                     [0.03, 0.06, 0.455, 0.445], [0.535, 0.06, 0.455, 0.445])]
    show_png(axs[0], png_apo, trim=True)
    show_png(axs[1], png_holo, trim=True)
    show_png(axs[2], png_apo_z)
    show_png(axs[3], png_holo_z)
    for ch, p in lig_px.items():
        u = (p - centre_px) / np.linalg.norm(p - centre_px)
        t = np.clip(p + u * 330 + ([-300, 0] if ch == "A" else [0, 0]), [260, 40], [W - 260, H - 40])
        axs[1].annotate(f"ZQZ ×3 on PCNA {ch}", xy=p, xytext=t,
                        fontsize=7.5, color=HEX["lig"], ha="center", path_effects=HALO,
                        arrowprops=dict(arrowstyle="-", lw=0.6, color=HEX["lig"]))
    for ax, px in ((axs[2], lab_apo), (axs[3], lab_holo)):
        draw_labels(ax, px, lab_txt, [INK] * len(lab_res), Wz, Hz, push=110, fontsize=7.5,
                    box=(120, 55))
    titles = ["1W60 · apo PCNA (3.15 Å)", "8GLA · AOH1996-1LE-bound caPCNA (3.77 Å)",
              "1W60 · PCNA A site, molecular surface", "8GLA · PCNA A site with bound ZQZ"]
    for ax, t, letter in zip(axs, titles, "abcd"):
        panel_letter(ax, letter, x=-0.065)
        ax.text(0.5, -0.015, t, transform=ax.transAxes, ha="center", va="top", fontsize=8, color=INK)
    handles = [Patch(fc=HEX["aoh"], ec="none", label="AOH1996-1LE contact residues (≤4.5 Å in 8GLA)"),
               Patch(fc=HEX["lig"], ec="none", label="ZQZ = AOH1996-1LE (sticks)")]
    fig.legend(handles=handles, loc="lower center", ncol=2, frameon=False, fontsize=7.5,
               bbox_to_anchor=(0.5, -0.005), handlelength=1.4, columnspacing=1.6)
    save(fig, "fig_s2_apo_1w60_vs_holo_8gla")


# ----------------------------------------------------------------------------- figure 3
def fig3_consensus_closeup() -> None:
    reset_scene()
    cmd.load(str(PREP / "1w60_trimer.pdb"), "apo")
    cmd.remove("elem H")
    cmd.hide("everything")
    cmd.show("cartoon", "apo")
    protomer_colors("apo")
    cmd.set("cartoon_transparency", 0.0)
    levels = (("s3", CORE), ("s2", FRINGE2), ("s1", FRINGE1))
    for col, rs in levels:
        sel = f"apo and chain A and {resi(rs)}"
        cmd.color(col, sel)
        cmd.show("sticks", f"{sel} and not name N+C+O")
    union = CORE + FRINGE2 + FRINGE1
    site, normal = site_normal(f"apo and chain A and {resi(union)}")
    W = H = 2000
    camera(site, normal, dist=118, slab=70)
    png = ray("fig3_consensus", W, H)
    anchors = project(np.array([anchor("apo", "A", r) for r in union]), W, H)
    colors = [HEX["s3"]] * len(CORE) + ["#1F6FA8"] * len(FRINGE2) + ["#5B8DB5"] * len(FRINGE1)
    texts = [f"{AA1[resname(f'apo and chain A and resi {r}')]}{r}" for r in union]

    fig = plt.figure(figsize=(7.2, 5.6))
    ax = fig.add_axes([0.0, 0.0, 0.72, 1.0])
    show_png(ax, png)
    draw_labels(ax, anchors, texts, colors, W, H, push=150, fontsize=7.5, box=(140, 58))

    # right column: legend + sequence map of the same residues
    lx = fig.add_axes([0.73, 0.0, 0.27, 1.0])
    lx.axis("off")
    lx.set_xlim(0, 1)
    lx.set_ylim(0, 1)
    rows = [("s3", "Core, 3/3 seeds", CORE), ("s2", "2/3 seeds", FRINGE2),
            ("s1", "Uncertain fringe, 1/3", FRINGE1)]
    y = 0.93
    lx.text(0.0, y + 0.045, "Seed support (seeds 42, 43, 44)", fontsize=8.5, fontweight="bold",
            color=INK, va="bottom")
    for col, name, rs in rows:
        lx.add_patch(FancyBboxPatch((0.0, y - 0.03), 0.07, 0.04, boxstyle="round,pad=0,rounding_size=0.008",
                                    fc=HEX[col], ec="none"))
        lx.text(0.11, y - 0.01, f"{name}  (n = {len(rs)})", fontsize=8, va="center", color=INK)
        lx.text(0.11, y - 0.055, ", ".join(str(r) for r in rs), fontsize=7, va="center",
                color=MUTED, wrap=True)
        y -= 0.13
    # sequence strip: residues 20-52 and 228-255 with support colouring
    y0 = y - 0.04
    lx.text(0.0, y0, "Position in sequence", fontsize=8.5, fontweight="bold", color=INK, va="bottom")
    support = {r: "s3" for r in CORE} | {r: "s2" for r in FRINGE2} | {r: "s1" for r in FRINGE1}
    for k, (a, b) in enumerate(((22, 49), (229, 254))):
        yy = y0 - 0.06 - k * 0.11
        n = b - a + 1
        cw = 0.98 / n
        for i, r in enumerate(range(a, b + 1)):
            fc = HEX[support[r]] if r in support else "#ECEAE6"
            lx.add_patch(plt.Rectangle((i * cw, yy), cw * 0.86, 0.035, fc=fc, ec="none"))
        for r in (a, b):
            i = r - a
            lx.text(i * cw + cw * 0.43, yy - 0.012, str(r), fontsize=6.5, ha="center", va="top",
                    color=MUTED)
    lx.text(0.0, y0 - 0.27,
            "Residue numbering: PDB author numbering, 1W60\nchain A. Membership from the frozen three-seed\nconsensus (final_consensus_1w60_20260815).",
            fontsize=6.8, color=MUTED, va="top", linespacing=1.35)
    save(fig, "fig_s3_consensus_support_closeup")


# ----------------------------------------------------------------------------- figure 4
def fig4_md_snapshots() -> None:
    snaps = META["md_snapshots"]
    reset_scene()
    for s in snaps:
        cmd.load(str(PREP / s["file"]), f"md{int(s['ns'])}")
    cmd.hide("everything")
    cand = "resi " + "+".join(f"{a}-{b}" for a, b in MD_WINDOWS)
    ref = f"resi {MD_REFERENCE[0]}-{MD_REFERENCE[1]}"
    for s in snaps:
        o = f"md{int(s['ns'])}"
        cmd.show("cartoon", o)
        protomer_colors(o)
        cmd.color("cand", f"{o} and {cand}")
        cmd.color("ref", f"{o} and {ref}")
    first = f"md{int(snaps[0]['ns'])}"
    W = H = 1400
    zc = np.mean([coords(f"{first} and chain A and resi {a}-{b} and name CA").mean(0)
                  for a, b in MD_WINDOWS + [MD_REFERENCE]], axis=0)
    zdir = np.array([0.0, 0.55, 1.0])
    Wz = Hz = 1400
    tops, zooms = [], []
    for s in snaps:
        o = f"md{int(s['ns'])}"
        cmd.disable("all")
        cmd.enable(o)
        cmd.hide("sticks")
        fit_front(f"{first} and name CA", margin=8)
        tops.append(ray(f"fig4_{o}_ring", W, H))
        cmd.show("sticks", f"{o} and chain A and ({cand} or {ref}) and not name N+C+O")
        cmd.color("cand", f"{o} and chain A and {cand} and elem C")
        cmd.color("ref", f"{o} and chain A and {ref} and elem C")
        camera(zc, zdir, dist=132, slab=75)
        zooms.append(ray(f"fig4_{o}_zoom", Wz, Hz))
    win_px = {}
    for a, b in MD_WINDOWS + [MD_REFERENCE]:
        win_px[(a, b)] = project(coords(f"{first} and chain A and resi {a}-{b} and name CA").mean(0), Wz, Hz)[0]

    fig = plt.figure(figsize=(7.2, 5.15))
    for i, s in enumerate(snaps):
        x0 = i / 3
        at = fig.add_axes([x0 + 0.005, 0.5, 1 / 3 - 0.01, 0.41])
        az = fig.add_axes([x0 + 0.005, 0.07, 1 / 3 - 0.01, 0.43])
        show_png(at, tops[i], trim=True)
        show_png(az, zooms[i])
        xc = x0 + 1 / 6
        fig.text(xc, 0.985, f"t = {s['ns']:.0f} ns", ha="center", va="top", fontsize=10,
                 fontweight="bold", color=INK)
        rm = s["core_ca_rmsd_nm"]
        fig.text(xc, 0.943, "reference frame" if rm == 0 else f"core-Cα RMSD {rm:.2f} nm",
                 ha="center", va="top", fontsize=7.5, color=MUTED)
        keys = list(win_px)
        draw_labels(az, np.array([win_px[k] for k in keys]), [f"{a}–{b}" for a, b in keys],
                    [HEX["ref"] if k == MD_REFERENCE else HEX["cand"] for k in keys],
                    Wz, Hz, push=150, fontsize=7.2, box=(190, 60))
        if i == 0:
            fig.text(0.0, 0.99, "a", fontsize=12, fontweight="bold", va="top", color=INK)
            panel_letter(az, "b", y=1.0)
    fig.text(0.5, 0.055, "b: close-up of PCNA A, same orientation at every time point",
             ha="center", va="top", fontsize=7.5, color=MUTED)
    handles = [Patch(fc=HEX["cand"], ec="none", label="Analysed candidate windows 28–32, 206–210, 239–243"),
               Patch(fc=HEX["ref"], ec="none", label="IDCL/PIP reference window 118–122")]
    fig.legend(handles=handles, loc="lower center", ncol=2, frameon=False, fontsize=7.5,
               bbox_to_anchor=(0.5, -0.04), handlelength=1.4, columnspacing=1.6)
    save(fig, "fig_s4_1axc_md_snapshots")


# ----------------------------------------------------------------------------- figure 5
def _graph_thumbnail(ax) -> None:
    """Residue graph drawn from real 1W60 chain-A CA coordinates near the site."""
    cmd.reinitialize()
    cmd.load(str(PREP / "1w60_trimer.pdb"), "apo")
    sel = f"apo and chain A and name CA and (byres (all within 9 of (apo and chain A and {resi(CORE)})))"
    stored.r = []
    cmd.iterate_state(1, sel, "stored.r.append((int(resi), x, y, z))")
    data = np.array(sorted(stored.r))
    rs, xyz = data[:, 0].astype(int), data[:, 1:]
    p = xyz[:, :2] - xyz[:, :2].mean(0)
    d = np.linalg.norm(xyz[:, None] - xyz[None], axis=2)
    for i in range(len(rs)):
        for j in range(i + 1, len(rs)):
            if abs(rs[i] - rs[j]) == 1:
                ax.plot(*p[[i, j]].T, color="#8A8A8A", lw=1.1, zorder=1)
            elif d[i, j] < 7.0:
                ax.plot(*p[[i, j]].T, color="#C9C4BB", lw=0.5, zorder=0)
    hot = np.isin(rs, CONS)
    ax.scatter(*p[~hot].T, s=9, c="#B5AFA5", zorder=2, lw=0)
    ax.scatter(*p[hot].T, s=13, c=HEX["cand"], zorder=3, lw=0)
    ax.set_aspect("equal")
    ax.axis("off")


def _card(fig, rect, num, title, body, badge, fc, body_size=6.7):
    """Rounded card with a numbered badge, a bold title and a short body; returns its axes."""
    ax = fig.add_axes(rect)
    ax.axis("off")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.add_patch(FancyBboxPatch((0.012, 0.012), 0.976, 0.976, boxstyle="round,pad=0,rounding_size=0.045",
                                fc=fc, ec="#D6D1C8", lw=0.8))
    w_in = rect[2] * fig.get_figwidth()
    h_in = rect[3] * fig.get_figheight()
    bx, by = 0.11 / w_in, 1 - 0.13 / h_in  # badge centre at a fixed physical inset
    ax.text(bx, by, num, fontsize=7.5, color="white", fontweight="bold", ha="center", va="center",
            bbox=dict(boxstyle="circle,pad=0.22", fc=badge, ec="none"))
    t = ax.text(bx + 0.11 / w_in, by, title, fontsize=8.2, fontweight="bold", color=INK, va="center")
    renderer = fig.canvas.get_renderer()
    limit = ax.get_window_extent(renderer).x1 - 0.12 * fig.dpi
    while t.get_window_extent(renderer).x1 > limit and t.get_fontsize() > 6.5:
        t.set_fontsize(t.get_fontsize() - 0.2)  # shrink long titles to fit the card
    ax.text(0.06 / w_in, by - 0.14 / h_in, body, fontsize=body_size, color="#3D3D3D", va="top",
            linespacing=1.32)
    return ax


def _inset(fig, rect, frac):
    """Axes inside the lower part of a card: frac = (x0, y0, w, h) in card units."""
    x, y, w, h = rect
    return fig.add_axes([x + frac[0] * w, y + frac[1] * h, frac[2] * w, frac[3] * h])


def _arrow(fig, p0, p1):
    fig.add_artist(FancyArrowPatch(p0, p1, transform=fig.transFigure, arrowstyle="-|>",
                                   mutation_scale=10, lw=1.0, color=INK, shrinkA=0, shrinkB=0))


def fig5_graphical_abstract() -> None:
    need = [RENDERS / "fig1a_trimer.png", RENDERS / "fig3_consensus.png"]
    need += [RENDERS / f"fig4_md{int(s['ns'])}_ring.png" for s in META["md_snapshots"]]
    if not all(p.exists() for p in need):
        fig1_pcna_1w60()
        fig3_consensus_closeup()
        fig4_md_snapshots()
    split = json.loads((REPO / "data/splits/cryptosite_homology30_split.json").read_text())["splits"]
    n_split = {k: len(v) for k, v in split.items()}

    fig = plt.figure(figsize=(7.2, 4.45))
    gap = 0.03
    # ---- top row: model development
    wt, ht, yt = (0.976 - 3 * gap) / 4, 0.365, 0.623
    xt = [0.012 + i * (wt + gap) for i in range(4)]
    top = [
        ("1", "Dataset", f"{sum(n_split.values())} CryptoSite structures;\nresidue positive if its Cα\nis within 6 Å of the ligand"),
        ("2", "Residue graph", "Nodes = residues; spatial\n+ sequential edges; 520-dim\nfeatures (40 + 480 ESM2)"),
        ("3", "PocketGNNXL", "Dual-branch graph attention;\none pocket score per residue;\nseeds 42 / 43 / 44"),
        ("4", "Homology-clean split", "MMseqs2 clusters at 30%\nidentity; no cluster crosses\na split (leakage audit PASS)"),
    ]
    rects_t = [[x, yt, wt, ht] for x in xt]
    for (num, title, body), r in zip(top, rects_t):
        _card(fig, r, num, title, body, INK, "#F6F4F0")

    # 1: per-residue label strip (schematic)
    a1 = _inset(fig, rects_t[0], (0.08, 0.1, 0.84, 0.3))
    a1.axis("off")
    a1.set_xlim(0, 16)
    a1.set_ylim(-1.2, 1.4)
    for i in range(16):
        a1.add_patch(plt.Rectangle((i + 0.08, 0), 0.84, 0.84, fc=HEX["cand"] if 6 <= i <= 9 else "#DDD8CF",
                                   ec="none"))
    a1.text(8, 1.05, "ligand", ha="center", va="bottom", fontsize=6.3, color=HEX["lig"], fontweight="bold")
    a1.text(0, -0.25, "residue labels (schematic)", fontsize=5.8, color=MUTED, va="top")
    # 2: real residue graph around the candidate site
    _graph_thumbnail(_inset(fig, rects_t[1], (0.12, 0.04, 0.76, 0.42)))
    # 3: architecture schematic
    a3 = _inset(fig, rects_t[2], (0.06, 0.06, 0.88, 0.38))
    a3.axis("off")
    a3.set_xlim(0, 10)
    a3.set_ylim(0, 4)
    for yy, lab in ((2.9, "spatial branch"), (0.6, "sequence branch")):
        a3.add_patch(FancyBboxPatch((0.05, yy - 0.6), 5.6, 1.2, boxstyle="round,pad=0,rounding_size=0.25",
                                    fc="white", ec="#BDB6AA", lw=0.7))
        a3.text(2.85, yy, lab, ha="center", va="center", fontsize=6, color=INK)
        a3.annotate("", xy=(6.65, 1.75), xytext=(5.7, yy),
                    arrowprops=dict(arrowstyle="-|>", lw=0.7, color=INK, mutation_scale=6))
    a3.add_patch(FancyBboxPatch((6.7, 0.75), 3.25, 2.0, boxstyle="round,pad=0,rounding_size=0.25",
                                fc=HEX["cand"], ec="none"))
    a3.text(8.33, 1.75, "pocket\nscore", ha="center", va="center", fontsize=6, color="white",
            fontweight="bold", linespacing=1.15)
    # 4: split bar with the real counts
    a4 = _inset(fig, rects_t[3], (0.07, 0.1, 0.86, 0.3))
    a4.axis("off")
    tot = sum(n_split.values())
    a4.set_xlim(0, tot)
    a4.set_ylim(-1.3, 1.2)
    x = 0
    for k, fc in (("train", "#BDB6AA"), ("val", "#8C857A"), ("test", INK)):
        a4.add_patch(plt.Rectangle((x, 0), n_split[k] - 0.4, 0.9, fc=fc, ec="none"))
        x += n_split[k]
    a4.text(tot / 2, -0.25, "  ·  ".join(f"{k} {n_split[k]}" for k in ("train", "val", "test")),
            ha="center", va="top", fontsize=6.2, color=INK)

    for i in range(3):
        _arrow(fig, (xt[i] + wt + 0.004, yt + ht / 2), (xt[i + 1] - 0.004, yt + ht / 2))

    # ---- bottom row: PCNA case study
    wb, hb, yb = (0.976 - 2 * gap) / 3, 0.545, 0.012
    xb = [0.012 + i * (wb + gap) for i in range(3)]
    bot = [
        ("5", "PCNA case study", "Score the apo homotrimer 1W60.\n8GLA (same site, bound ligand) was\nin fine-tuning: not an independent test."),
        ("6", "Targeted consensus", "Three seeds agree on an 11-residue\ncore; 16 residues reach ≥2/3. Region\noverlaps the AOH1996-1LE site."),
        ("7", "Exploratory MD", "1AXC, one complete 25 ns replicate;\ncandidate windows not more mobile\nthan IDCL; no positive control."),
    ]
    rects_b = [[x, yb, wb, hb] for x in xb]
    for (num, title, body), r in zip(bot, rects_b):
        _card(fig, r, num, title, body, HEX["cand"], "white", body_size=6.6)

    def put(ax, png, crop=None):
        im = Image.open(png)
        im = im.crop(crop(im) if crop else content_box(im, pad=10))
        ax.imshow(im)
        ax.axis("off")

    put(_inset(fig, rects_b[0], (0.08, 0.04, 0.84, 0.58)), RENDERS / "fig1a_trimer.png")
    put(_inset(fig, rects_b[1], (0.06, 0.04, 0.88, 0.58)), RENDERS / "fig3_consensus.png",
        crop=lambda im: (int(im.width * 0.03), int(im.height * 0.18), int(im.width * 0.82), int(im.height * 0.74)))
    snaps = META["md_snapshots"]
    for k, sn in enumerate(snaps):
        ax = _inset(fig, rects_b[2], (0.04 + k * 0.315, 0.1, 0.30, 0.5))
        put(ax, RENDERS / f"fig4_md{int(sn['ns'])}_ring.png")
        ax.set_title(f"{sn['ns']:.0f} ns", fontsize=6.5, color=MUTED, pad=1.5)

    for i in range(2):
        _arrow(fig, (xb[i] + wb + 0.004, yb + hb / 2), (xb[i + 1] - 0.004, yb + hb / 2))
    # elbow from card 4 to card 5
    xa, xc, ymid = xt[3] + wt / 2, xb[0] + wb / 2, (yt + yb + hb) / 2
    fig.add_artist(Line2D([xa, xa, xc], [yt - 0.003, ymid, ymid], transform=fig.transFigure,
                          lw=1.0, color=INK))
    _arrow(fig, (xc, ymid), (xc, yb + hb + 0.004))
    save(fig, "fig_s5_graphical_abstract")


FIGS = {"fig1": fig1_pcna_1w60, "fig2": fig2_apo_vs_holo, "fig3": fig3_consensus_closeup,
        "fig4": fig4_md_snapshots, "fig5": fig5_graphical_abstract}

if __name__ == "__main__":
    for key in (sys.argv[1:] or list(FIGS)):
        print(f"== {key}")
        FIGS[key]()
