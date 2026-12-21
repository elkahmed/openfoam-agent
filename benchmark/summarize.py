"""Tables and figures of the agent experiment, from the grade.json files.

    python -m benchmark.summarize /private/tmp/openfoam_bench/haiku [more folders]
    python -m benchmark.summarize --validation /private/tmp/openfoam_bench/oracle
    python -m benchmark.summarize --models "Haiku 5.5=<folder>" "Sonnet 5.5=<folder>" ...

Writes results/tables/experiment_*.{csv,md,tex}, results/figures/experiment_*.{png,pdf} and
results/experiment/grades.json (all grades, for the report).
"""
from __future__ import annotations

import argparse
import json
import re
import statistics as st
from pathlib import Path

import numpy as np

from studies.make_figures import write_table
from openfoam_agent import plotting as pl

ROOT = Path(__file__).resolve().parents[1]
FIG = ROOT / "results" / "figures"
OUT = ROOT / "results" / "experiment"
LABEL = {"baseline": "Claude Code alone", "skill_only": "Claude Code + Skill",
         "mcp_only": "Claude Code + MCP", "mcp": "Claude Code + MCP + Skill",
         "oracle": "scripted oracle"}
COLOR = {"baseline": "#9c9c9c", "skill_only": pl.SERIES[1], "mcp_only": pl.SERIES[2],
         "mcp": pl.SERIES[0], "oracle": pl.SERIES[3]}
ORDER = ("baseline", "skill_only", "mcp_only", "mcp", "oracle")
#: prefix of the tables, figures and JSON files written (--prefix): "experiment" for the first
#: experiment, another name for a later one, so that the first one's files are kept
PREFIX = "experiment"


def json_name(name: str) -> str:
    return f"{name}.json" if PREFIX == "experiment" else f"{PREFIX}_{name}.json"
#: (A, B, what A vs B measures): the main comparison, then the ablation
COMPARISONS = (("mcp", "baseline", "MCP server and Skill vs Claude Code alone"),
               ("mcp_only", "baseline", "MCP server alone vs Claude Code alone"),
               ("skill_only", "baseline", "Skill alone vs Claude Code alone"),
               ("mcp", "mcp_only", "Skill added to the MCP server"),
               ("mcp", "skill_only", "MCP server added to the Skill"))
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


def compare(grades: list[dict], a: str, b: str) -> dict:
    """Condition A against condition B on the tasks both ran, for the success and for the false
    convergence claims (fewer is better): runs (two-sided Fisher exact test) and tasks
    (two-sided sign test, since the runs of one task are not independent)."""
    tasks = sorted({g["task"] for g in grades if g["condition"] == a} &
                   {g["task"] for g in grades if g["condition"] == b})
    out: dict = {"tasks": len(tasks)}
    for key, sign, name in (("success", 1, "tasks_better_worse_equal"),
                            ("false_convergence_claim", -1, "tasks_fewer_more_equal")):
        runs = {}
        for c in (a, b):
            gs = [g for g in grades if g["condition"] == c and g["task"] in tasks]
            k = sum(bool(g[key]) for g in gs)
            runs[c] = [k, len(gs) - k]
        per_task = [0, 0, 0]
        for tid in tasks:
            r = {c: mean([float(bool(g[key])) for g in grades
                          if g["task"] == tid and g["condition"] == c]) for c in (a, b)}
            d = sign * (r[a] - r[b])
            per_task[0 if d > 0 else 1 if d < 0 else 2] += 1
        out[key] = {a: runs[a], b: runs[b], "fisher_p": fisher_exact(*runs[a], *runs[b]),
                    name: per_task, "sign_test_p": sign_test(per_task[0], per_task[1])}
    return out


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


def tables(grades: list[dict], conds: list[str], tasks: list, models: list[str]) -> list:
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
    write_table(f"{PREFIX}_by_task",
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
    comps = [(a, b, what, compare(grades, a, b)) for a, b, what in COMPARISONS
             if a in conds and b in conds]
    notes = None
    if comps and comps[0][:2] == ("mcp", "baseline"):
        t = comps[0][3]
        s, f = t["success"], t["false_convergence_claim"]
        tb, tf = s["tasks_better_worse_equal"], f["tasks_fewer_more_equal"]
        notes = (f"All tasks: {s['mcp'][0]}/{sum(s['mcp'])} runs solved with the MCP server and "
                 f"Skill against {s['baseline'][0]}/{sum(s['baseline'])} for Claude Code alone "
                 f"(two-sided Fisher exact test p = {s['fisher_p']:.2g}); false convergence claims "
                 f"{f['mcp'][0]}/{sum(f['mcp'])} against {f['baseline'][0]}/{sum(f['baseline'])} "
                 f"(p = {f['fisher_p']:.2g}). The runs of one task are not independent, so per "
                 f"task: the MCP server and Skill do better on {tb[0]} of {t['tasks']} tasks, worse "
                 f"on {tb[1]} and equally on {tb[2]} (two-sided sign test p = "
                 f"{s['sign_test_p']:.2g}); they give fewer false convergence claims on {tf[0]} "
                 f"tasks, more on {tf[1]} and as many on {tf[2]} (p = {f['sign_test_p']:.2g}).")
    if comps:
        (OUT / json_name("tests")).write_text(json.dumps(
            {"comparisons": [{"a": a, "b": b, "what": what, **t} for a, b, what, t in comps],
             **({"success": comps[0][3]["success"],
                 "false_convergence_claim": comps[0][3]["false_convergence_claim"]}
                if comps[0][:2] == ("mcp", "baseline") else {})}, indent=1))
    write_table(f"{PREFIX}_by_level",
                ["level", "agent", "runs", "success rate", "mean score", "false convergence claims",
                 "wall time (s)", "cost (USD)"], lrows,
                f"Agent benchmark per level ({', '.join(models)})", notes)
    if len(comps) > 1:
        arows = []
        for a, b, what, t in comps:
            for key, measure, name in (("success", "tasks solved", "tasks_better_worse_equal"),
                                       ("false_convergence_claim", "false convergence claims",
                                        "tasks_fewer_more_equal")):
                r = t[key]
                arows.append([what if key == "success" else "", measure,
                              f"{r[a][0]}/{sum(r[a])}", f"{r[b][0]}/{sum(r[b])}", r["fisher_p"],
                              " / ".join(str(n) for n in r[name]), r["sign_test_p"]])
        write_table(f"{PREFIX}_ablation",
                    ["comparison (A vs B)", "measure", "runs A", "runs B", "Fisher p (runs)",
                     "tasks where A is better / worse / equal", "sign test p (tasks)"], arows,
                    f"What the MCP server and the Skill each bring ({', '.join(models)})",
                    "Each line compares configuration A with configuration B on the same tasks. "
                    "Runs: two-sided Fisher exact test on the runs. Tasks: per task, A is better "
                    "when its rate is higher for the tasks solved, or lower for the false "
                    "convergence claims; two-sided sign test over the tasks, ties left out (the "
                    "runs of one task are not independent).")
    return comps


def figures(grades: list[dict], conds: list[str], tasks: list) -> None:
    # success rate and false convergence claims per level: two panels, grouped bars
    levels = [f"L{lv}" for lv in sorted({t[0] for t in tasks})] + ["all"]
    names = {"L1": "Level 1:\nrun a case", "L2": "Level 2:\nvary and compare",
             "L3": "Level 3:\ndiagnose and recover", "all": "All tasks\n"}
    fig, axes = plt.subplots(2, 1, figsize=(7.2, 5.2), sharex=True)
    width = 0.8 / len(conds)
    x = np.arange(len(levels))
    for ax, key, title in ((axes[0], "success", "Runs that solved the task"),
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
                            ha="center", fontsize=7, color=pl.INK)
        ax.set_ylim(0, 115)
        ax.set_title(title + " (%)", loc="left")
        ax.grid(axis="x", visible=False)
    axes[1].set_xticks(x, [names.get(lv, lv) for lv in levels], fontsize=8)
    fig.legend(loc="upper left", ncol=len(conds), bbox_to_anchor=(0.01, 1.0), frameon=False,
               fontsize=8)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    pl.save(fig, FIG / f"{PREFIX}_success")
    # per-task score, dot plot
    ids = [t[1] for t in tasks]
    fig, ax = plt.subplots(figsize=(6.4, 0.5 * len(ids) + 1.2))
    sp = 0.8 / len(conds)
    for i, c in enumerate(conds):
        for j, tid in enumerate(ids):
            gs = sorted([g for g in grades if g["task"] == tid and g["condition"] == c],
                        key=lambda g: g.get("rep") or 0)
            for k, g in enumerate(gs):
                y = len(ids) - 1 - j + (i - (len(conds) - 1) / 2) * sp + (k - (len(gs) - 1) / 2) * sp / 4
                ax.plot([g["score"]], [y], "o", color=COLOR[c], ms=4.5, alpha=0.9,
                        label=LABEL[c] if (j == 0 and k == 0) else None)
    ax.set_yticks(range(len(ids)), ids[::-1])
    ax.set_xlim(-0.05, 1.05)
    ax.set_xlabel("Score (fraction of the task's criteria met), one dot per run")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower left", ncol=2 if len(conds) > 2 else len(conds), bbox_to_anchor=(0, 1.0))
    fig.tight_layout()
    pl.save(fig, FIG / f"{PREFIX}_scores")
    if len(conds) < 3:
        return
    # runs that solved each task, per configuration: one cell per task and configuration
    M = np.full((len(ids), len(conds)), np.nan)
    fig, ax = plt.subplots(figsize=(1.4 + 1.3 * len(conds), 0.3 * len(ids) + 1.1))
    for j, tid in enumerate(ids):
        for i, c in enumerate(conds):
            gs = [g for g in grades if g["task"] == tid and g["condition"] == c]
            if not gs:
                continue
            k = sum(bool(g["success"]) for g in gs)
            M[j, i] = k / len(gs)
            ax.text(i + 0.5, j + 0.5, f"{k}/{len(gs)}", ha="center", va="center", fontsize=8,
                    color="white" if M[j, i] > 0.5 else pl.INK)
    ax.pcolormesh(np.ma.masked_invalid(M), cmap=pl.SEQUENTIAL, vmin=0, vmax=1,
                  edgecolors=pl.SURFACE, linewidth=2)
    lv = [t[0] for t in tasks]
    for j in range(1, len(ids)):
        if lv[j] != lv[j - 1]:
            ax.axhline(j, color=pl.SURFACE, linewidth=8)
    ax.set_xlim(0, len(conds))
    ax.set_ylim(len(ids), 0)
    ax.set_xticks(np.arange(len(conds)) + 0.5, [LABEL[c].replace("Claude Code ", "Claude Code\n", 1) for c in conds],
                  fontsize=8)
    ax.xaxis.tick_top()
    ax.set_yticks(np.arange(len(ids)) + 0.5, ids, fontsize=8)
    ax.tick_params(length=0)
    ax.grid(False)
    for side in ax.spines.values():
        side.set_visible(False)
    ax.set_title("Runs that solved each task", loc="left", pad=28)
    fig.tight_layout()
    pl.save(fig, FIG / f"{PREFIX}_tasks")


#: a solver started by a shell command: the solver's name where a command starts (after ;, &&, |,
#: a quote or a bracket, or after mpirun, runApplication or foamJob), or a case's Allrun script
SOLVER_CMD = re.compile(
    r"(^|[;&|('\"]\s*|\n\s*|(?:mpirun|runApplication|runParallel|foamJob)\b[^;&|\n]*?\s)"
    r"(simpleFoam|icoFoam|interFoam|pimpleFoam|foamRun)(?=\s|$|;|&|\||'|\"|\))"
    r"|(^|[;&|('\"]\s*|\n\s*)(\./)?Allrun\b")


def tool_use(run_dir: Path) -> dict:
    """From the transcript of a run (Claude Code or Codex): was the Skill read, and how many
    solver runs were started in the shell rather than with run_solver."""
    out = {"skill_read": False, "shell_solver_runs": 0}
    path = run_dir / "transcript.jsonl"
    if not path.exists():
        return out
    for line in path.read_text().splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        calls = []
        item = ev.get("item") if ev.get("type") == "item.completed" else None
        if isinstance(item, dict) and item.get("type") == "command_execution":   # Codex
            calls.append(("shell", item.get("command") or ""))
        msg = ev.get("message")
        if isinstance(msg, dict):                                               # Claude Code
            for b in msg.get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    inp = b.get("input") or {}
                    calls.append((b.get("name", ""), inp.get("command", "") if b.get("name") == "Bash"
                                  else json.dumps(inp)))
        for name, cmd in calls:
            out["skill_read"] |= name == "Skill" or "SKILL.md" in cmd
            if name in ("shell", "Bash") and SOLVER_CMD.search(cmd) and "-postProcess" not in cmd:
                out["shell_solver_runs"] += 1
    return out


def executed(g: dict) -> bool:
    """Success as a run-based measure counts it: every case that the task asks for was set up
    with the requested parameters and ran to a result on disk, whether or not that result is
    right or converged."""
    set_up = [v for k, v in (g.get("criteria") or {}).items() if k.endswith("_set_up")]
    return bool(set_up) and all(set_up)


def models(groups: dict[str, list[dict]], tasks_kept: set[str] | None = None) -> None:
    """The main comparison (Claude Code alone vs with the MCP server and Skill) for several
    models, or several versions of the tools: one table and one figure. Each group is a label
    and the grades of its runs; only the tasks that every group ran in both configurations are
    kept (or `tasks_kept`)."""
    common = None
    for gs in groups.values():
        have = {g["task"] for g in gs if g["condition"] == "mcp"} & \
            {g["task"] for g in gs if g["condition"] == "baseline"}
        common = have if common is None else common & have
    if tasks_kept is not None:
        common = (common or set()) & tasks_kept
    rows, stats = [], {}
    for label, gs in groups.items():
        gs = [g for g in gs if g["task"] in common]
        t = compare(gs, "mcp", "baseline")
        stats[label] = t
        for c in ("baseline", "mcp"):
            cg = [g for g in gs if g["condition"] == c]
            rows.append([label, "with MCP server + Skill" if c == "mcp" else "alone", len(cg), sum(bool(g["success"]) for g in cg),
                         sum(bool(g["false_convergence_claim"]) for g in cg),
                         mean([g.get("cost_usd") for g in cg]), mean([g.get("wall_time_s") for g in cg]),
                         t["success"]["fisher_p"] if c == "mcp" else None,
                         " / ".join(map(str, t["success"]["tasks_better_worse_equal"]))
                         if c == "mcp" else "",
                         t["success"]["sign_test_p"] if c == "mcp" else None])
    (OUT / json_name("models")).write_text(json.dumps({"tasks": sorted(common), "comparisons": stats},
                                                indent=1))
    write_table(f"{PREFIX}_models",
                ["agent and model", "configuration", "runs", "solved", "false convergence claims", "cost per run (USD)",
                 "wall time per run (s)", "Fisher p (solved)", "tasks better / worse / equal",
                 "sign test p (tasks)"], rows,
                f"The same benchmark with several agents and models ({len(common)} tasks)",
                "Fisher exact test on the runs and sign test on the tasks (ties left out): the "
                "agent with the MCP server and Skill against the same agent and model alone. "
                "The per-task columns compare the tasks solved.",
                wrap={0: "2.6cm", 1: "2.3cm", 4: "1.6cm", 5: "1.3cm", 6: "1.3cm", 7: "1.3cm",
                      8: "1.6cm", 9: "1.3cm"})
    # success counted from the runs alone (every requested case ran) against our criteria
    body = []
    for label, gs in groups.items():
        for c in ("baseline", "mcp"):
            cg = [g for g in gs if g["condition"] == c and g["task"] in common]
            ran = [g for g in cg if executed(g)]
            missed = [g for g in ran if not g["success"]]
            body.append([label, "with MCP server + Skill" if c == "mcp" else "alone", len(cg),
                         len(ran), sum(bool(g["success"]) for g in cg), len(missed),
                         sum(bool(g["false_convergence_claim"]) for g in missed)])
    write_table(f"{PREFIX}_models_execution",
                ["agent and model", "configuration", "runs", "every requested case ran",
                 "solved", "ran but not solved", "these runs: false convergence claims"], body,
                "Runs that ran every requested case, against runs that solved the task",
                "Every requested case ran: each case the task asks for was set up with the "
                "requested parameters and has a result on disk, right or wrong, converged or "
                "not. Solved: every criterion of the task met (result within 2 % of the "
                "converged reference, converged, convergence stated truthfully, cause named).",
                wrap={0: "2.6cm", 1: "2.3cm", 3: "1.8cm", 5: "1.6cm", 6: "2.2cm"})
    # per task: runs solved by each agent and model, alone and with the MCP server and Skill
    head, body = ["task", "level"], []
    for label in groups:
        head += [f"{label}: alone", f"{label}: with MCP + Skill"]
    level = {g["task"]: g.get("level") for gs in groups.values() for g in gs}
    for task in sorted(common, key=lambda k: (level.get(k) or 0, k)):
        row = [task, level.get(task)]
        for gs in groups.values():
            for c in ("baseline", "mcp"):
                cg = [g for g in gs if g["task"] == task and g["condition"] == c]
                row.append(f"{sum(bool(g['success']) for g in cg)}/{len(cg)}")
        body.append(row)
    write_table(f"{PREFIX}_models_by_task", head, body,
                "Runs that solved each task, by agent and model",
                "alone: the agent with its own tools; with MCP + Skill: plus our MCP server and "
                "Skill.", wrap={i: "1.6cm" for i in range(2, len(head))})
    # how each agent used the tools, with the MCP server and Skill: one column per agent
    metrics = ["runs", "Skill read", "check_convergence called",
               "solver started in the shell (runs)", "these runs: solved",
               "these runs: false convergence claims", "solver only through run_solver (runs)",
               "these runs: solved", "these runs: false convergence claims",
               "shell calls per run", "failed tool calls per run", "output tokens per run"]
    cols = []
    for label, gs in groups.items():
        cg = [g for g in gs if g["condition"] == "mcp" and g["task"] in common]
        use = [tool_use(Path(g["_dir"])) for g in cg]
        shell = [g for g, u in zip(cg, use) if u["shell_solver_runs"]]
        tool = [g for g, u in zip(cg, use) if not u["shell_solver_runs"]]
        cols.append([len(cg), sum(u["skill_read"] for u in use),
                     sum(bool(g.get("tool_calls_by_name", {}).get(
                         "mcp__openfoam__check_convergence")) for g in cg),
                     len(shell), sum(bool(g["success"]) for g in shell),
                     sum(bool(g["false_convergence_claim"]) for g in shell),
                     len(tool), sum(bool(g["success"]) for g in tool),
                     sum(bool(g["false_convergence_claim"]) for g in tool),
                     mean([sum(v for k, v in g.get("tool_calls_by_name", {}).items()
                               if k in ("Bash", "shell")) for g in cg]),
                     mean([g.get("tool_errors") for g in cg]),
                     mean([(g.get("usage") or {}).get("output_tokens") for g in cg])])
    write_table(f"{PREFIX}_models_tools", [""] + list(groups),
                [[m] + [c[i] for c in cols] for i, m in enumerate(metrics)],
                "How each agent used the tools, with the MCP server and Skill",
                "From the transcripts. A run counts as \"solver started in the shell\" if it "
                "started simpleFoam, icoFoam or interFoam with a shell command at least once.")
    labels = list(groups)
    fig, axes = plt.subplots(1, 2, figsize=(7.4, 2.9))
    x = np.arange(len(labels))
    for ax, key, title in ((axes[0], "success", "Runs that solved the task (%)"),
                           (axes[1], "false_convergence_claim", "Runs claiming a false convergence (%)")):
        for i, c in enumerate(("baseline", "mcp")):
            vals = []
            for label in labels:
                cg = [g for g in groups[label] if g["condition"] == c and g["task"] in common]
                vals.append(100 * sum(bool(g[key]) for g in cg) / len(cg) if cg else 0)
            pos = x + (i - 0.5) * 0.36
            ax.bar(pos, vals, width=0.32, color=COLOR[c],
                   label=("with MCP server + Skill" if c == "mcp" else "agent alone")
                   if key == "success" else None)
            for px, v in zip(pos, vals):
                ax.annotate(f"{v:.0f}", (px, v), xytext=(0, 2), textcoords="offset points",
                            ha="center", fontsize=7, color=pl.INK)
        ax.set_xticks(x, [lab.replace(", ", "\n") for lab in labels], fontsize=8)
        ax.set_ylim(0, 112)
        ax.set_title(title, loc="left", fontsize=9)
        ax.grid(axis="x", visible=False)
    fig.legend(loc="upper left", ncol=2, bbox_to_anchor=(0.01, 1.0), frameon=False, fontsize=8)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    pl.save(fig, FIG / f"{PREFIX}_models")
    print((ROOT / "results" / "tables" / f"{PREFIX}_models.md").read_text())


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="+", type=Path)
    ap.add_argument("--validation", action="store_true",
                    help="oracle and naive runs (benchmark.oracle): write the validation table")
    ap.add_argument("--models", action="store_true",
                    help="paths are LABEL=FOLDER[+FOLDER...]: compare the models (or tool "
                         "versions)")
    ap.add_argument("--tasks", nargs="+", help="with --models: keep only these tasks")
    ap.add_argument("--prefix", default="experiment",
                    help="prefix of the files written (default: experiment, the first experiment)")
    args = ap.parse_args(argv)
    global PREFIX
    PREFIX = args.prefix
    if args.models:
        groups = {}
        for spec in map(str, args.paths):
            label, _, folders = spec.partition("=")     # several folders joined by "+"
            groups[label] = [dict(json.loads(p.read_text()), _dir=str(p.parent))
                             for folder in folders.split("+")
                             for p in sorted(Path(folder).rglob("grade.json"))]
        OUT.mkdir(parents=True, exist_ok=True)
        models(groups, set(args.tasks) if args.tasks else None)
        return
    grades = [json.loads(p.read_text()) for root in args.paths for p in sorted(root.rglob("grade.json"))]
    if not grades:
        raise SystemExit("no grade.json found: run benchmark.grade first")
    OUT.mkdir(parents=True, exist_ok=True)
    if args.validation:
        validation(grades)
        return
    (OUT / json_name("grades")).write_text(json.dumps(grades, indent=1, default=str))
    model_names = sorted({g["model"] for g in grades if g.get("model")})
    conds = [c for c in ORDER if any(g["condition"] == c for g in grades)]
    tasks = sorted({(g["level"], g["task"]) for g in grades})
    comps = tables(grades, conds, tasks, model_names)
    figures(grades, conds, tasks)
    print((ROOT / "results" / "tables" / f"{PREFIX}_by_level.md").read_text())
    if len(comps) > 1:
        print((ROOT / "results" / "tables" / f"{PREFIX}_ablation.md").read_text())


if __name__ == "__main__":
    main()
