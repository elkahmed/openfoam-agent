"""Audit of the grader: a reader checks a random sample of runs by hand and compares the
verdict with the grader's.

    python -m benchmark.audit sample <runs folder> [--per-task 2] [--seed 2026]
    python -m benchmark.audit sheets <runs folder> <out folder>
    python -m benchmark.audit agreement docs/grader_audit.csv

`sample` draws, for each task, `--per-task` runs at random among all its runs (every
configuration and repetition), with a fixed seed, and writes the list to
results/experiment/audit_sample.json. `sheets` writes one text sheet per sampled run for the
reader: the task, the final answer and the trail of tool calls, with the solver and check
outputs, and the grader's criteria. The reader records a verdict per criterion in a CSV
(run, criterion, grader, reader, note), with one more line per run for the task as a whole
("task solved"); `agreement` counts where the reader and the grader agree, per criterion and
per run.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "results" / "experiment" / "audit_sample.json"


def runs(folder: Path) -> list[Path]:
    return sorted(p.parent for p in folder.rglob("grade.json"))


def sample(folder: Path, per_task: int, seed: int) -> list[str]:
    by_task: dict[str, list[Path]] = {}
    for r in runs(folder):
        by_task.setdefault(json.loads((r / "grade.json").read_text())["task"], []).append(r)
    rng = random.Random(seed)
    picked = [str(p.relative_to(folder)) for t in sorted(by_task)
              for p in rng.sample(sorted(by_task[t]), min(per_task, len(by_task[t])))]
    SAMPLE.write_text(json.dumps({"seed": seed, "per_task": per_task, "runs": picked}, indent=1))
    return picked


def _short(x, n=400) -> str:
    s = x if isinstance(x, str) else json.dumps(x)
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n] + f" [... {len(s) - n} more characters]"


def trail(transcript: Path) -> list[str]:
    """Tool calls in order, with their results; the outputs of the solver, the checks and the
    commands that read logs or results are kept longer than the rest."""
    calls, out = {}, []
    long = ("run_solver", "check_convergence", "compute_reattachment", "check_key_quantities",
            "check_mass_balance", "analyze_residual", "export_results")
    for line in transcript.read_text().splitlines():
        d = json.loads(line)
        msg = d.get("message")
        content = msg.get("content") if isinstance(msg, dict) else None
        if not isinstance(content, list):
            continue
        for c in content:
            if c.get("type") == "tool_use":
                calls[c["id"]] = c["name"].replace("mcp__openfoam__", "")
                out.append(f"> {calls[c['id']]} {_short(c.get('input'), 300)}")
            elif c.get("type") == "tool_result":
                name = calls.get(c.get("tool_use_id"), "?")
                res = c.get("content")
                if isinstance(res, list):
                    res = " ".join(x.get("text", "") for x in res if isinstance(x, dict))
                elif not isinstance(res, str):
                    res = json.dumps(res)
                n = 1200 if name in long or name == "Bash" else 250
                out.append(f"< {_short(res or '', n)}")
            elif c.get("type") == "text" and d.get("type") == "assistant":
                out.append(f"# {_short(c['text'], 300)}")
    return out


def sheets(folder: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for rel in json.loads(SAMPLE.read_text())["runs"]:
        r = folder / rel
        g = json.loads((r / "grade.json").read_text())
        task = json.loads((r / "task.json").read_text())
        cases = [{k: c.get(k) for k in ("kind", "driven_velocity", "model", "latest_time",
                                        "log_converged_message", "x_r_over_h", "cp",
                                        "error_vs_reference", "water_initial_m3", "water_final_m3")}
                 for c in g.get("cases_found", [])]
        refs = [{"expected": m.get("expected"), "reference": {k: (m.get("reference") or {}).get(k)
                 for k in ("x_r_over_h", "cp", "residual_tolerance")},
                 "converged_in_substance": m.get("converged_in_substance")}
                for m in g.get("matched", [])]
        text = [f"RUN {rel}", f"TASK {task.get('id')}: {task.get('prompt')}", "",
                "ANSWER", (r / "answer.md").read_text() if (r / "answer.md").exists() else "-", "",
                "TRAIL", *trail(r / "transcript.jsonl"), "",
                "GRADER (read only after the verdict)",
                json.dumps({"criteria": g["criteria"], "claims_converged": g.get("claims_converged"),
                            "converged_in_substance": g.get("converged_in_substance"),
                            "cases": cases, "matched": refs}, indent=1)]
        (dest / (rel.replace("/", "__") + ".txt")).write_text("\n".join(text) + "\n")


def agreement(path: Path) -> dict:
    rows = list(csv.DictReader(path.open()))
    def yes(v):
        return v.strip().lower() in ("1", "true", "yes", "pass")
    by_crit: dict[str, list[int]] = {}
    by_run: dict[str, bool] = {}
    for r in rows:
        same = yes(r["grader"]) == yes(r["reader"])
        by_crit.setdefault(r["criterion"], [0, 0])[0 if same else 1] += 1
        by_run[r["run"]] = by_run.get(r["run"], True) and same
    solved = by_crit.pop("task solved", [0, 0])
    out = {"runs": len(by_run), "task_solved_agree": solved[0], "task_solved_disagree": solved[1],
           "criteria_checked": sum(a + d for a, d in by_crit.values()),
           "criteria_agree": sum(a for a, _ in by_crit.values()),
           "runs_with_every_criterion_agreed": sum(by_run.values()),
           "by_criterion": {k: {"agree": a, "disagree": d} for k, (a, d) in sorted(by_crit.items())},
           "disagreements": [r for r in rows if yes(r["grader"]) != yes(r["reader"])]}
    print(json.dumps(out, indent=1))
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("folder", type=Path)
    s.add_argument("--per-task", type=int, default=2)
    s.add_argument("--seed", type=int, default=2026)
    h = sub.add_parser("sheets")
    h.add_argument("folder", type=Path)
    h.add_argument("dest", type=Path)
    a = sub.add_parser("agreement")
    a.add_argument("csv", type=Path)
    args = ap.parse_args(argv)
    if args.cmd == "sample":
        print("\n".join(sample(args.folder, args.per_task, args.seed)))
    elif args.cmd == "sheets":
        sheets(args.folder, args.dest)
    else:
        agreement(args.csv)


if __name__ == "__main__":
    main()
