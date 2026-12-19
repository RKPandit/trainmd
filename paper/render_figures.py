# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib==3.9.2"]
# ///
"""Draw the paper's figures (vector PDF) from their committed data files — the plotting environment is this script's
own (locked in render_figures.py.lock), separate from the harness: pyproject.toml, uv.lock and the image are untouched.

    uv run --locked --script paper/render_figures.py

Inputs: paper/figures/f1_error_components.json, paper/figures/f2_grid.json (written by `python -m
paper.exhibits.build`, which asserts every value). Outputs: the matching .pdf files. Sized for a 6.5-inch text width,
fonts >= 8 pt at that size, colourblind-safe (Okabe–Ito) and distinguishable in greyscale (marker shape and fill,
hatching), no title inside the figure, no timestamp in the PDF.
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("pdf")
import matplotlib.pyplot as plt  # noqa: E402

FIG = Path(__file__).resolve().parent / "figures"
WIDTH = 6.5
BLUE, ORANGE, GREY, BLACK = "#0072B2", "#E69F00", "#BBBBBB", "#000000"   # Okabe–Ito
plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 8, "axes.labelsize": 8, "xtick.labelsize": 8, "ytick.labelsize": 8,
    "legend.fontsize": 8, "pdf.fonttype": 42, "axes.spines.top": False, "axes.spines.right": False,
    "axes.linewidth": 0.6, "xtick.major.width": 0.6, "ytick.major.width": 0.6, "hatch.linewidth": 0.6,
})
NO_DATE = {"CreationDate": None, "ModDate": None}


def _panel_label(ax, s):
    ax.text(-0.02, 1.02, s, transform=ax.transAxes, fontsize=9, fontweight="bold", ha="right", va="bottom")


def f1() -> None:
    d = json.loads((FIG / "f1_error_components.json").read_text())
    lab = d["labels"]
    fig, (a, b) = plt.subplots(1, 2, figsize=(WIDTH, 2.9), layout="constrained", gridspec_kw={"width_ratios": [1.15, 1.0]})
    rows = d["panel_a"]
    ys = list(range(len(rows)))[::-1]
    h = 0.36
    for y, r in zip(ys, rows):
        a.barh(y + h / 2, r["detection"], h, color=BLUE, edgecolor=BLACK, linewidth=0.5,
               label=lab["detection"] if y == ys[0] else None)
        a.barh(y - h / 2, r["false_alarm"], h, color="white", edgecolor=BLACK, hatch="////", linewidth=0.5,
               label=lab["false_alarm"] if y == ys[0] else None)
        a.text(r["detection"] + 0.02, y + h / 2, f"{r['detection_k']}/{r['detection_n']}", va="center", fontsize=8)
        a.text(r["false_alarm"] + 0.02, y - h / 2, f"{r['false_alarm_k']}/{r['false_alarm_n']}", va="center", fontsize=8)
    a.set_yticks(ys, [f"{r['protocol']}\n{r['configuration']}" for r in rows])
    a.set_xlim(0, 1.0)
    a.set_xlabel("Rate")
    fig.legend(*a.get_legend_handles_labels(), loc="outside upper left", ncol=2, frameon=False, handlelength=1.4)
    _panel_label(a, "A")
    rows = d["panel_b"]
    ys = list(range(len(rows)))[::-1]
    for y, r in zip(ys, rows):
        primary = r["measure"] == rows[0]["measure"]
        b.errorbar(r["estimate"], y, xerr=[[r["estimate"] - r["lo"]], [r["hi"] - r["estimate"]]], fmt="o" if primary else "s",
                   color=BLACK, mfc=BLACK if primary else "white", ms=4.5, elinewidth=0.9, capsize=2.5)
        b.text(r["hi"] + 0.02, y, f"{r['estimate']:.3f}", va="center", fontsize=8)   # as printed in numbers.json
    b.axvline(0, color=GREY, linewidth=0.8, zorder=0)
    b.set_yticks(ys, [f"{r['protocol']}, {r['faults']} faults:\n{r['measure']}" for r in rows])
    b.set_xlim(-0.05, 0.8)
    b.set_xticks([0.0, 0.2, 0.4, 0.6])
    b.set_xlabel("Gain, 95% CI")
    _panel_label(b, "B")
    fig.savefig(FIG / "f1_error_components.pdf", metadata=NO_DATE)     # page = figsize: fonts stay 8 pt at 6.5 in
    plt.close(fig)


def f2() -> None:
    d = json.loads((FIG / "f2_grid.json").read_text())
    lab = d["labels"]
    rows = d["rows"]
    fig, ax = plt.subplots(figsize=(WIDTH, 3.4), layout="constrained")
    ys = list(range(len(rows)))[::-1]
    off = 0.14
    for y, r in zip(ys, rows):
        o, s = r["no_reference"], r["statistics"]
        ax.plot([o["J"], s["J"]], [y, y], color=GREY, linewidth=1.6, zorder=1)
        ax.plot([o["lo"], o["hi"]], [y + off, y + off], color=BLACK, linewidth=0.8, zorder=2)
        ax.plot([s["lo"], s["hi"]], [y - off, y - off], color=BLUE, linewidth=0.8, zorder=2)
        ax.plot(o["J"], y, "o", ms=5.5, mfc="white", mec=BLACK, mew=1.0, zorder=3,
                label=lab["off"] if y == ys[0] else None)
        ax.plot(s["J"], y, "s", ms=5.0, mfc=BLUE, mec=BLACK, mew=0.6, zorder=3,
                label=lab["stats"] if y == ys[0] else None)
    ax.set_yticks(ys, [f"{r['configuration']}, {r['protocol']}" for r in rows])
    for i in range(2, len(rows), 2):          # separate the configurations
        ax.axhline(ys[i] + 0.5, color=GREY, linewidth=0.4, zorder=0)
    lo = min(min(r["no_reference"]["lo"], r["statistics"]["lo"]) for r in rows)
    ax.set_xlim(min(0.0, lo - 0.05), 1.04)          # room for points and intervals at J = 1
    ax.axvline(0, color=GREY, linewidth=0.6, zorder=0)
    ax.set_xlabel(f"{lab['x']} (descriptive; 95% case-bootstrap intervals)")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=2, frameon=False)
    fig.savefig(FIG / "f2_grid.pdf", metadata=NO_DATE)
    plt.close(fig)


if __name__ == "__main__":
    f1()
    f2()
    print(f"render_figures: wrote {FIG / 'f1_error_components.pdf'} and {FIG / 'f2_grid.pdf'}")
