"""Architecture diagram of the system (results/figures/architecture.{png,pdf}).

    python -m studies.architecture
"""
from __future__ import annotations

from pathlib import Path

from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

from openfoam_agent import plotting as pl

plt = pl.plt
FIG = Path(__file__).resolve().parents[1] / "results" / "figures"
EDGE = "#c2c2c2"
FILL = "#f6f8fb"
ACCENT = pl.BLUE[100]


def box(ax, x, y, w, h, title, lines=(), fill=FILL, bold=True):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.008,rounding_size=0.012",
                                fc=fill, ec=EDGE, lw=0.9))
    ax.text(x + 0.012, y + h - 0.016, title, ha="left", va="top", fontsize=9.2,
            fontweight="bold" if bold else "normal", color=pl.INK)
    for i, t in enumerate(lines):
        ax.text(x + 0.012, y + h - 0.052 - i * 0.032, t, ha="left", va="top", fontsize=7.6,
                color=pl.INK2)


def arrow(ax, a, b, text=None, rad=0.0, offset=(0, 0.012)):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=9, lw=1.0, color=pl.INK2,
                                 connectionstyle=f"arc3,rad={rad}", shrinkA=2, shrinkB=2))
    if text:
        mx, my = (a[0] + b[0]) / 2 + offset[0], (a[1] + b[1]) / 2 + offset[1]
        ax.text(mx, my, text, ha="center", va="bottom", fontsize=7.4, color=pl.INK2)


def main() -> None:
    fig = plt.figure(figsize=(7.4, 4.1))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(-0.005, 1.012)
    ax.set_ylim(0, 0.56)
    ax.axis("off")
    box(ax, 0.01, 0.39, 0.20, 0.13, "Request", ["natural language,", "e.g. \"pitzDaily at 15 m/s,", "assess convergence\""])
    box(ax, 0.01, 0.06, 0.20, 0.25, "Results", ["report.md: settings,", "results, convergence,", "limitations", "figures (png, pdf)", "tables (csv), VTK"])
    box(ax, 0.28, 0.06, 0.25, 0.46, "Agent: Claude Code", ["LLM: plans, decides,", "recovers from errors,", "interprets results", "", "(any MCP client works:", "Codex, Gemini CLI, ...)"],
        fill=ACCENT)
    box(ax, 0.30, 0.09, 0.21, 0.15, "Skill: openfoam-cfd", ["workflow, convergence", "rules, fault playbook,", "reporting rules"], fill="#ffffff")
    box(ax, 0.60, 0.06, 0.20, 0.46, "MCP server", ["20 tools, stdio:", "create / inspect case", "configure, set BC,", "edit, restore", "generate_mesh", "run_solver", "check_convergence:", " residuals, mass,", " key quantity, Courant", "reattachment, export,", "write_report"])
    box(ax, 0.835, 0.30, 0.16, 0.22, "Docker", ["OpenFOAM v2406", "blockMesh, setFields", "simpleFoam, icoFoam", "interFoam", "postProcess"])
    box(ax, 0.835, 0.06, 0.16, 0.18, "Case files", ["runs/<case>/", "0, constant, system,", "logs, history.jsonl"])
    arrow(ax, (0.21, 0.455), (0.28, 0.455))
    arrow(ax, (0.28, 0.185), (0.21, 0.185))
    arrow(ax, (0.53, 0.36), (0.60, 0.36), "tool\ncall")
    arrow(ax, (0.60, 0.28), (0.53, 0.28), "JSON\nresult", offset=(0, -0.058))
    arrow(ax, (0.80, 0.41), (0.835, 0.41))
    arrow(ax, (0.835, 0.15), (0.80, 0.15))
    arrow(ax, (0.915, 0.30), (0.915, 0.24))
    pl.save(fig, FIG / "architecture")


if __name__ == "__main__":
    main()
