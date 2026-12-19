"""Tables and figures of the agent experiment, from the grade.json files.

    python -m benchmark.summarize /private/tmp/openfoam_bench/haiku [more folders]
    python -m benchmark.summarize --validation /private/tmp/openfoam_bench/oracle

Writes results/tables/experiment_*.{csv,md,tex}, results/figures/experiment_*.{png,pdf} and
results/experiment/grades.json (all grades, for the report).
"""
from __future__ import annotations

import argparse
import json
import statistics as st
from pathlib import Path

import numpy as np

from studies.make_figures import write_table
from openfoam_agent import plotting as pl

ROOT = Path(__file__).resolve().parents[1]
FIG = ROOT / "results" / "figures"
OUT = ROOT / "results" / "experiment"
LABEL = {"baseline": "Claude Code alone", "mcp": "Claude Code + MCP + Skill", "oracle": "scripted oracle"}
COLOR = {"mcp": pl.SERIES[0], "baseline": "#9c9c9c", "oracle": pl.SERIES[2]}
plt = pl.plt


def mean(xs):
    xs = [x for x in xs if x is not None]
    return st.mean(xs) if xs else None


def validation(grades: list[dict]) -> None:
    """Table of the benchmark validation: the scripted oracle must pass every task, the naive
    control (tutorial settings, convergence always claimed) must be rejected."""
    (OUT / "validation_grades.json").write_text(json.dumps(grades, indent=1, default=str))
    by = {(g["task"], g["condition"]): g for g in grades}
    tasks = sorted({(g["level"], g["task"]) for g in grades})
    rows = []
    for lvl, tid in tasks:
        o, n = by.get((tid, "oracle")), by.get((tid, "naive"))
        failed = [k.replace("_", " ") for k, v in (n or {}).get("criteria", {}).items() if not v]
        rows.append([tid, lvl,
                     ("pass" if o["success"] else "FAIL") if o else "-",
                     f"{sum(o['criteria'].values())}/{len(o['criteria'])}" if o else "-",
                     o.get("wall_time_s") if o else None,
                     ("rejected" if not n["success"] else "ACCEPTED") if n else "-",
                     ("yes" if n["false_convergence_claim"] else "no") if n else "-",
                     ", ".join(failed) if n else "-"])
    write_table("benchmark_validation",
                ["task", "level", "oracle", "criteria met", "oracle time (s)", "naive control",
                 "false convergence claim flagged", "criteria failed by the naive control"], rows,
                "Validation of the benchmark: scripted oracle and naive control",
                "Oracle: scripted solution with the MCP tools (correct settings, residual tolerance "
                "1e-4); every task must pass. Naive control: tutorial settings, trusts the solver's "
                "message and always claims convergence; the grader must reject it.")
    print((ROOT / "results" / "tables" / "benchmark_validation.md").read_text())


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="+", type=Path)
    ap.add_argument("--validation", action="store_true",
                    help="oracle and naive runs (benchmark.oracle): write the validation table")
    args = ap.parse_args(argv)
    grades = [json.loads(p.read_text()) for root in args.paths for p in sorted(root.rglob("grade.json"))]
    if not grades:
        raise SystemExit("no grade.json found: run benchmark.grade first")
    OUT.mkdir(parents=True, exist_ok=True)
    if args.validation:
        validation(grades)
        return
    (OUT / "grades.json").write_text(json.dumps(grades, indent=1, default=str))
    models = sorted({g["model"] for g in grades if g.get("model")})
    conds = [c for c in ("baseline", "mcp", "oracle") if any(g["condition"] == c for g in grades)]
    tasks = sorted({(g["level"], g["task"]) for g in grades})
    rows = []
    for lvl, tid in tasks:
        for c in conds:
            gs = [g for g in grades if g["task"] == tid and g["condition"] == c]
            if not gs:
                continue
            rows.append([tid, lvl, LABEL[c], len(gs), mean([float(g["success"]) for g in gs]),
                         mean([g["score"] for g in gs]),
                         sum(g["false_convergence_claim"] for g in gs),
                         mean([g.get("turns") for g in gs]), mean([g.get("tool_calls") for g in gs]),
                         mean([g.get("solver_runs") for g in gs]),
                         mean([g.get("wall_time_s") for g in gs]), mean([g.get("cost_usd") for g in gs])])
    write_table("experiment_by_task",
                ["task", "level", "agent", "runs", "success rate", "mean score",
                 "false convergence claims", "turns", "tool calls", "solver runs", "wall time (s)",
                 "cost (USD)"], rows,
                f"Agent benchmark per task ({', '.join(models)})",
                "Success: every criterion of the task met. Score: fraction of criteria met. False "
                "convergence claim: the answer says converged while the result differs from the "
                "converged reference by more than 0.5 %. Cost: API price of the tokens used.")
    lrows = []
    for lvl in sorted({t[0] for t in tasks}) + ["all"]:
        for c in conds:
            gs = [g for g in grades if g["condition"] == c and (lvl == "all" or g["level"] == lvl)]
            if gs:
                lrows.append([f"L{lvl}" if lvl != "all" else "all", LABEL[c], len(gs),
                              mean([float(g["success"]) for g in gs]), mean([g["score"] for g in gs]),
                              sum(g["false_convergence_claim"] for g in gs),
                              mean([g.get("wall_time_s") for g in gs]),
                              mean([g.get("cost_usd") for g in gs])])
    write_table("experiment_by_level",
                ["level", "agent", "runs", "success rate", "mean score", "false convergence claims",
                 "wall time (s)", "cost (USD)"], lrows,
                f"Agent benchmark per level ({', '.join(models)})")
    # success rate per level, grouped bars with values at the tips
    levels = [r[0] for r in lrows if r[1] == LABEL[conds[0]]]
    fig, ax = plt.subplots(figsize=(6.4, 2.9))
    width = 0.8 / len(conds)
    x = np.arange(len(levels))
    for i, c in enumerate(conds):
        vals = [next((r[3] for r in lrows if r[0] == lv and r[1] == LABEL[c]), 0) for lv in levels]
        pos = x - 0.4 + width * (i + 0.5)
        ax.bar(pos, [100 * v for v in vals], width=min(width * 0.85, 0.3), color=COLOR[c],
               label=LABEL[c])
        for px, v in zip(pos, vals):
            ax.annotate(f"{100 * v:.0f} %", (px, 100 * v), xytext=(0, 2), textcoords="offset points",
                        ha="center", fontsize=8, color=pl.INK)
    ax.set_xticks(x, ["Level 1: run a valid case" if lv == "L1" else
                      "Level 2: vary / compare" if lv == "L2" else
                      "Level 3: diagnose / recover" if lv == "L3" else "All tasks" for lv in levels],
                  fontsize=8)
    ax.set_ylim(0, 112)
    ax.set_ylabel("Tasks fully solved (%)")
    ax.grid(axis="x", visible=False)
    ax.legend(loc="upper left", ncol=len(conds), bbox_to_anchor=(0, 1.13))
    fig.tight_layout()
    pl.save(fig, FIG / "experiment_success")
    # per-task score, dot plot
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    ids = [t[1] for t in tasks]
    for i, c in enumerate(conds):
        for j, tid in enumerate(ids):
            gs = [g["score"] for g in grades if g["task"] == tid and g["condition"] == c]
            if gs:
                y = len(ids) - 1 - j + (i - (len(conds) - 1) / 2) * 0.22
                ax.plot(gs, [y] * len(gs), "o", color=COLOR[c], ms=6, alpha=0.9,
                        label=LABEL[c] if j == 0 else None)
    ax.set_yticks(range(len(ids)), ids[::-1])
    ax.set_xlim(-0.05, 1.05)
    ax.set_xlabel("Score (fraction of the task's criteria met), one dot per run")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower left", ncol=len(conds), bbox_to_anchor=(0, 1.0))
    fig.tight_layout()
    pl.save(fig, FIG / "experiment_scores")
    print((ROOT / "results" / "tables" / "experiment_by_level.md").read_text())


if __name__ == "__main__":
    main()
