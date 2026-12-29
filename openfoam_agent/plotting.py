"""One visual style for every figure (report, agent exports, studies).

Colours come from a validated categorical palette, used in a fixed order;
magnitudes use a single-hue ramp; signed quantities (backflow vs forward flow)
use a blue <-> red diverging map centred on zero with a neutral grey midpoint.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm  # noqa: E402

SURFACE = "#ffffff"
INK = "#191919"
INK2 = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
#: categorical slots, always used in this order
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
#: a fixed colour per OpenFOAM field, the same in every figure
FIELD_COLORS = {"Ux": SERIES[0], "Uy": SERIES[1], "p": SERIES[2], "k": SERIES[3],
                "epsilon": SERIES[4], "omega": SERIES[5], "Uz": SERIES[6], "nuTilda": SERIES[7],
                "alpha.water": SERIES[6], "p_rgh": SERIES[2], "T": SERIES[6]}
BLUE = {100: "#cce3fd", 150: "#b6d5f8", 200: "#9dc8f7", 250: "#84b9f3", 300: "#6aabf1",
        350: "#519ced", 400: "#338ced", 450: "#257de0", 500: "#2370cd", 550: "#1b64be",
        600: "#1757ac", 650: "#0f4a96", 700: "#0e3d7e"}
#: red arm of the diverging map, mirroring the blue steps
RED = ["#fde0e0", "#f9b4b4", "#f38283", "#ec4647", "#c93233", "#a02324", "#771819"]

SEQUENTIAL = LinearSegmentedColormap.from_list("seq_blue", [BLUE[k] for k in sorted(BLUE)])
DIVERGING = LinearSegmentedColormap.from_list(
    "div_blue_red", [BLUE[700], BLUE[550], BLUE[400], BLUE[250], BLUE[100], "#efefef",
                     RED[0], RED[1], RED[2], RED[3], RED[4], RED[6]])


def ordinal(n: int) -> list[str]:
    """n ordered steps of the blue ramp (light -> dark), all clearing 2:1 on white."""
    keys = [250, 300, 350, 400, 450, 500, 550, 600, 650, 700]
    if n == 1:
        return [BLUE[450]]
    idx = [round(i * (len(keys) - 1) / (n - 1)) for i in range(n)]
    return [BLUE[keys[i]] for i in idx]


def diverging_norm(vmin: float, vmax: float, center: float = 0.0) -> TwoSlopeNorm:
    return TwoSlopeNorm(vmin=min(vmin, center - 1e-12), vcenter=center, vmax=max(vmax, center + 1e-12))


def apply_style() -> None:
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"],
        "font.size": 9.5,
        "axes.titlesize": 10,
        "axes.titleweight": "regular",
        "axes.titlecolor": INK,
        "axes.labelsize": 9.5,
        "axes.labelcolor": INK2,
        "axes.edgecolor": AXIS,
        "axes.linewidth": 0.8,
        "axes.facecolor": SURFACE,
        "axes.grid": True,
        "axes.axisbelow": True,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "grid.linestyle": "-",
        "xtick.color": INK2,
        "ytick.color": INK2,
        "xtick.labelsize": 8.5,
        "ytick.labelsize": 8.5,
        "legend.frameon": False,
        "legend.fontsize": 8.5,
        "legend.labelcolor": INK2,
        "lines.linewidth": 1.5,
        "lines.solid_capstyle": "round",
        "lines.solid_joinstyle": "round",
        "lines.markersize": 6,
        "lines.markeredgecolor": SURFACE,
        "lines.markeredgewidth": 1.2,
        "figure.facecolor": SURFACE,
        "figure.dpi": 100,
        "savefig.dpi": 220,
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.04,
        "text.color": INK,
        "mathtext.default": "regular",
    })


def reference_line(ax, y: float, label: str, horizontal: bool = True, x_text=None) -> None:
    """Dashed reference line (threshold, experiment) ending in its name and value."""
    kw = dict(color=INK2, lw=1.1, ls=(0, (6, 4)), zorder=1.5)
    if horizontal:
        ax.axhline(y, **kw)
        x = ax.get_xlim()[1] if x_text is None else x_text
        ax.annotate(label, (x, y), xytext=(-2, 3), textcoords="offset points", ha="right",
                    va="bottom", color=INK2, fontsize=8)
    else:
        ax.axvline(y, **kw)
        ax.annotate(label, (y, ax.get_ylim()[1]), xytext=(3, -2), textcoords="offset points",
                    ha="left", va="top", color=INK2, fontsize=8)


def save(fig, path_stem, formats=("png", "pdf")) -> list[str]:
    """Save a figure as PNG (for screens) and PDF (vector, for the report). The PDF carries no
    creation date, so that drawing the same figure again gives the same file."""
    path_stem = Path(path_stem)
    path_stem.parent.mkdir(parents=True, exist_ok=True)
    out = []
    for ext in formats:
        p = path_stem.with_suffix("." + ext)
        fig.savefig(p, metadata={"CreationDate": None} if ext == "pdf" else None)
        out.append(str(p))
    plt.close(fig)
    return out


apply_style()


def fraction_levels(n: int = 11):
    """Contour levels for a volume fraction in [0, 1]. The outer levels are padded: tricontourf
    leaves values exactly at the top level (pure water, alpha = 1) and round-off values just
    below 0 unfilled, which shows up as blank patches."""
    import numpy as np
    levels = np.linspace(0, 1, n)
    levels[0], levels[-1] = -1e-6, 1 + 1e-6
    return levels
