"""Architecture diagram of the system (results/figures/architecture.{png,pdf}).

    python -m studies.architecture
"""
from __future__ import annotations

from pathlib import Path

from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

from openfoam_agent import plotting as pl

plt = pl.plt
FIG = Path(__file__).resolve().parents[1] / "results" / "figures"
TITLE = "#204d9a"
EDGE, FILL = "#b9c3d3", "#ffffff"          # what already exists
OUR_EDGE, OUR_FILL = "#204d9a", "#e3edfa"  # what we developed


def box(ax, x, y, w, h, title, lines=(), ours=False):
    """A box with its title and one line of text per entry; x, y: lower left corner."""
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.07",
                                fc=OUR_FILL if ours else FILL, ec=OUR_EDGE if ours else EDGE,
                                lw=1.3 if ours else 1.0))
    ax.text(x + 0.12, y + h - 0.13, title, ha="left", va="top", fontsize=9.6, fontweight="bold",
            color=TITLE)
    for i, text in enumerate(lines):
        ax.text(x + 0.12, y + h - 0.41 - i * 0.205, text, ha="left", va="top", fontsize=8.2,
                color=pl.INK)


def arrow(ax, a, b, text=None, both=False, offset=(0, 0.07)):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle="<|-|>" if both else "-|>", mutation_scale=10,
                                 lw=1.1, color=pl.INK2, shrinkA=0, shrinkB=0))
    if text:
        ax.text((a[0] + b[0]) / 2 + offset[0], (a[1] + b[1]) / 2 + offset[1], text, ha="center",
                va="bottom", fontsize=8.2, fontweight="bold", color=TITLE)


def main() -> None:
    fig = plt.figure(figsize=(7.4, 3.0))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 7.4)
    ax.set_ylim(0.15, 3.15)
    ax.axis("off")
    box(ax, 0.05, 2.15, 1.30, 0.95, "User", ["one request in", "plain English"])
    box(ax, 0.05, 0.55, 1.30, 0.95, "Report", ["results, figures,", "checks, limits"])
    box(ax, 1.80, 1.85, 1.60, 1.25, "Existing agent",
        ["Claude Code or Codex:", "plans the steps, calls", "the tools, answers"])
    box(ax, 1.80, 0.55, 1.60, 0.95, "Our Skill", ["workflow, common", "faults, report rules"], ours=True)
    box(ax, 3.98, 0.55, 1.62, 2.55, "Our MCP server", ["20 tools:"], ours=True)
    for i, text in enumerate(["create, configure a case", "inspect it for faults", "mesh and run (3 tries)",
                              "check the convergence", "check the physics", "figures and report",
                              "run history"]):
        ax.text(4.10, 2.46 - i * 0.235, "•", ha="left", va="top", fontsize=8.2, color=TITLE)
        ax.text(4.20, 2.46 - i * 0.235, text, ha="left", va="top", fontsize=8.0, color=pl.INK)
    box(ax, 6.05, 1.85, 1.30, 1.25, "OpenFOAM", ["v2406, running", "in Docker"])
    box(ax, 6.05, 0.55, 1.30, 0.95, "Case folder", ["settings, logs,", "results"])
    arrow(ax, (1.35, 2.62), (1.80, 2.62))
    arrow(ax, (3.40, 2.62), (3.98, 2.62), "MCP", both=True)
    arrow(ax, (2.60, 1.50), (2.60, 1.85), "loads", offset=(0.28, -0.10))
    arrow(ax, (1.80, 2.05), (1.02, 1.50))
    arrow(ax, (5.60, 2.62), (6.05, 2.62), both=True)
    arrow(ax, (5.60, 1.02), (6.05, 1.02), both=True)
    ax.text(0.05, 0.21, "Light blue: what we developed. The agent itself is not modified.", ha="left",
            va="bottom", fontsize=8.6, color=pl.INK)
    pl.save(fig, FIG / "architecture")


if __name__ == "__main__":
    main()
