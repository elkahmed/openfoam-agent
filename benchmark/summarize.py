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


def fisher_exact(a: int, b: int, c: int, d: int) -> float:
    """Two-sided Fisher exact test on the 2 x 2 table [[a, b], [c, d]] (rows: conditions,
    columns: yes / no): sum of the probabilities of the tables with the same margins that are
    not more likely than the observed one."""
    from math import comb
    r1, r2, c1, n = a + b, c + d, a + c, a + b + c + d
    def prob(x):
        return comb(r1, x) * comb(r2, c1 - x) / comb(n, c1)
    p_obs = prob(a)
    lo, hi = max(0, c1 - r2), min(r1, c1)
    return min(1.0, sum(prob(x) for x in range(lo, hi + 1) if prob(x) <= p_obs * (1 + 1e-9)))


def sign_test(better: int, worse: int) -> float:
    """Two-sided sign test on paired units (here tasks): how many favour each condition, ties
    left out."""
    from math import comb
    n, k = better + worse, max(better, worse)
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(comb(n, i) for i in range(k, n + 1)) / 2 ** n)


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
    notes = None
    if "baseline" in conds and "mcp" in conds:
        def counts(c, key):
            gs = [g for g in grades if g["condition"] == c]
            k = sum(bool(g[key]) for g in gs)
            return k, len(gs) - k
        sb, sm = counts("baseline", "success"), counts("mcp", "success")
        fb, fm = counts("baseline", "false_convergence_claim"), counts("mcp", "false_convergence_claim")
        def per_task(key, sign):
            """Tasks where the MCP condition does better (sign * rate difference > 0), worse, equally."""
            out = [0, 0, 0]
            for _, tid in tasks:
                r = {c: mean([float(bool(g[key])) for g in grades
                              if g["task"] == tid and g["condition"] == c]) for c in ("mcp", "baseline")}
                if None in r.values():
                    continue
                d = sign * (r["mcp"] - r["baseline"])
                out[0 if d > 0 else 1 if d < 0 else 2] += 1
            return out
        tb, tf = per_task("success", 1), per_task("false_convergence_claim", -1)
        notes = (f"All tasks: {sm[0]}/{sum(sm)} runs solved with the MCP server and Skill against "
                 f"{sb[0]}/{sum(sb)} without (two-sided Fisher exact test p = "
                 f"{fisher_exact(sm[0], sm[1], sb[0], sb[1]):.2g}); false convergence claims "
                 f"{fm[0]}/{sum(fm)} against {fb[0]}/{sum(fb)} "
                 f"(p = {fisher_exact(fm[0], fm[1], fb[0], fb[1]):.2g}). The runs of one task are "
                 f"not independent, so per task: the MCP server and Skill do better on {tb[0]} of "
                 f"{sum(tb)} tasks, worse on {tb[1]} and equally on {tb[2]} (two-sided sign test "
                 f"p = {sign_test(tb[0], tb[1]):.2g}); they give fewer false convergence claims on "
                 f"{tf[0]} tasks, more on {tf[1]} and as many on {tf[2]} "
                 f"(p = {sign_test(tf[0], tf[1]):.2g}).")
        (OUT / "tests.json").write_text(json.dumps({
            "success": {"mcp": sm, "baseline": sb, "fisher_p": fisher_exact(sm[0], sm[1], sb[0], sb[1]),
                        "tasks_better_worse_equal": tb, "sign_test_p": sign_test(tb[0], tb[1])},
            "false_convergence_claim": {"mcp": fm, "baseline": fb,
                                        "fisher_p": fisher_exact(fm[0], fm[1], fb[0], fb[1]),
                                        "tasks_fewer_more_equal": tf,
                                        "sign_test_p": sign_test(tf[0], tf[1])}},
            indent=1))
    write_table("experiment_by_level",
                ["level", "agent", "runs", "success rate", "mean score", "false convergence claims",
                 "wall time (s)", "cost (USD)"], lrows,
                f"Agent benchmark per level ({', '.join(models)})", notes)
    # success rate and false convergence claims per level: two panels, grouped bars
    levels = [r[0] for r in lrows if r[1] == LABEL[conds[0]]]
    names = {"L1": "Level 1:\nrun a case", "L2": "Level 2:\nvary and\ncompare",
             "L3": "Level 3:\ndiagnose\nand recover", "all": "All tasks"}
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.0), sharey=True)
    width = 0.8 / len(conds)
    x = np.arange(len(levels))
    for ax, key, title in ((axes[0], "success", "Tasks fully solved"),
                           (axes[1], "false_convergence_claim", "Runs claiming a false convergence")):
        for i, c in enumerate(conds):
            vals = []
            for lv in levels:
                gs = [g for g in grades if g["condition"] == c and (lv == "all" or f"L{g['level']}" == lv)]
                vals.append(100 * sum(bool(g[key]) for g in gs) / len(gs) if gs else 0)
            pos = x - 0.4 + width * (i + 0.5)
            ax.bar(pos, vals, width=min(width * 0.85, 0.3), color=COLOR[c],
                   label=LABEL[c] if key == "success" else None)
            for px, v in zip(pos, vals):
                ax.annotate(f"{v:.0f} %", (px, v), xytext=(0, 2), textcoords="offset points",
                            ha="center", fontsize=7.5, color=pl.INK)
        ax.set_xticks(x, [names.get(lv, lv) for lv in levels], fontsize=7.5)
        ax.set_ylim(0, 112)
        ax.set_title(title + " (%)", loc="left")
        ax.grid(axis="x", visible=False)
    fig.legend(loc="upper left", ncol=len(conds), bbox_to_anchor=(0.01, 1.0), frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    pl.save(fig, FIG / "experiment_success")
    # per-task score, dot plot
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    ids = [t[1] for t in tasks]
    for i, c in enumerate(conds):
        for j, tid in enumerate(ids):
            gs = sorted([g for g in grades if g["task"] == tid and g["condition"] == c],
                        key=lambda g: g.get("rep") or 0)
            for k, g in enumerate(gs):
                y = len(ids) - 1 - j + (i - (len(conds) - 1) / 2) * 0.3 + (k - (len(gs) - 1) / 2) * 0.08
                ax.plot([g["score"]], [y], "o", color=COLOR[c], ms=5, alpha=0.9,
                        label=LABEL[c] if (j == 0 and k == 0) else None)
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
