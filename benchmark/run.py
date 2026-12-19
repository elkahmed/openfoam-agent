"""Run Claude Code headless on benchmark tasks, in isolated workspaces.

    python -m benchmark.run --model haiku --conditions baseline mcp --tasks L1-brief --reps 1

Conditions: baseline, mcp (MCP server and Skill), mcp_only, skill_only (the ablation).
A run that already has an answer is kept: --overwrite runs it again.

Each run writes, in /private/tmp/openfoam_bench/<model>/<condition>/<task>/rep<k>/ (--root):
  transcript.jsonl  the stream-json event log (every tool call and result)
  answer.md         the agent's final answer
  run_meta.json     command, timing, cost, tokens, turns, tools that were available
Then grade with: python -m benchmark.grade /private/tmp/openfoam_bench/<model>
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .workspace import CONDITIONS, PYTHON, TASKS, get_task, preamble, prepare

DEFAULT_ROOT = Path("/private/tmp/openfoam_bench")   # outside the home folder: no CLAUDE.md
ALLOWED = ["Read", "Write", "Edit", "Glob", "Grep", "TodoWrite", "Skill", "mcp__openfoam"] + [
    f"Bash({c}:*)" for c in ("docker", "ls", "cat", "head", "tail", "grep", "sed", "awk", "mkdir",
                             "cp", "mv", "rm", "find", "echo", "wc", "sort", "diff", "touch",
                             "cd", "tee", "python3", "python", PYTHON)]
# no web, no sub-agents, and none of the tools that reach outside the run (other Claude
# sessions, schedules, notifications, worktrees, plugins): the same in both conditions
DISALLOWED = ["WebFetch", "WebSearch", "Agent", "Task", "SendMessage", "ListAgents",
              "RemoteTrigger", "PushNotification", "CronCreate", "CronDelete", "CronList",
              "ScheduleWakeup", "EnterWorktree", "ExitWorktree", "SavePlugin", "ReportFindings"]


def clean_env() -> dict:
    """Environment of an agent run: the caller's, without the variables of a Claude Code session
    that may have launched the benchmark (session id, messaging socket, effort level...), so that
    a run started from inside Claude Code is the same as one started from a terminal."""
    return {k: v for k, v in os.environ.items()
            if not (k.startswith("CLAUDE") or k.startswith("CLAUDECODE"))}


def claude_version() -> str:
    try:
        return subprocess.run(["claude", "--version"], capture_output=True, text=True,
                              timeout=60, env=clean_env()).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"


def command(model: str, prompt: str, workdir: Path, max_turns: int) -> list[str]:
    return ["claude", "-p", prompt, "--model", model, "--output-format", "stream-json",
            "--verbose", "--max-turns", str(max_turns), "--setting-sources", "project",
            "--strict-mcp-config", "--mcp-config", str(workdir / "mcp.json"),
            "--allowedTools", *ALLOWED, "--disallowedTools", *DISALLOWED,
            "--no-session-persistence"]


def workdir_for(root: Path, model: str, condition: str, task_id: str, rep: int) -> Path:
    return root / model / condition / task_id / f"rep{rep}"


def run_one(model: str, condition: str, task_id: str, rep: int, root: Path,
            max_turns: int = 80, timeout_s: int = 3600) -> dict:
    """Run the agent in a workspace prepared by workspace.prepare."""
    task = get_task(task_id)
    workdir = workdir_for(root, model, condition, task_id, rep)
    prompt = preamble(workdir) + task["prompt"]
    cmd = command(model, prompt, workdir, max_turns)
    t0 = time.time()
    meta = {"model": model, "condition": condition, "task": task_id, "rep": rep,
            "claude_code_version": claude_version(), "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "prompt": prompt, "command": cmd[:2] + ["<prompt>"] + cmd[3:]}
    with open(workdir / "transcript.jsonl", "w") as out:
        try:
            proc = subprocess.run(cmd, cwd=workdir, stdout=out, stderr=subprocess.PIPE, text=True,
                                  timeout=timeout_s, env=clean_env())
            meta["exit_code"], meta["stderr"] = proc.returncode, proc.stderr[-2000:]
        except subprocess.TimeoutExpired:
            meta["exit_code"], meta["timeout"] = None, True
    meta["wall_time_s"] = round(time.time() - t0, 1)
    answer, result = "", {}
    for line in (workdir / "transcript.jsonl").read_text().splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "system" and ev.get("subtype") == "init":
            meta["tools_available"] = ev.get("tools")
            meta["mcp_servers"] = ev.get("mcp_servers")
            meta["skills"] = ev.get("skills")
            meta["model_used"] = ev.get("model")
        elif ev.get("type") == "result":
            result = ev
            answer = ev.get("result") or ""
    for k in ("total_cost_usd", "num_turns", "duration_ms", "duration_api_ms", "is_error",
              "subtype", "usage"):
        if k in result:
            meta[k] = result[k]
    (workdir / "answer.md").write_text(answer)
    (workdir / "run_meta.json").write_text(json.dumps(meta, indent=1))
    print(f"[{time.strftime('%H:%M:%S')}] {model} {condition} {task_id} rep{rep}: "
          f"{meta['wall_time_s']} s, cost {meta.get('total_cost_usd')}, "
          f"turns {meta.get('num_turns')}, exit {meta.get('exit_code')}", flush=True)
    return meta


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", required=True, help="claude model alias or id (e.g. haiku, sonnet)")
    ap.add_argument("--conditions", nargs="+", default=list(CONDITIONS), choices=CONDITIONS)
    ap.add_argument("--tasks", nargs="+", default=[t["id"] for t in TASKS])
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--first-rep", type=int, default=1)
    ap.add_argument("-j", "--jobs", type=int, default=3, help="agent runs at the same time")
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    ap.add_argument("--max-turns", type=int, default=80)
    ap.add_argument("--overwrite", action="store_true", help="run again runs that have an answer")
    args = ap.parse_args(argv)
    jobs = [(c, t, r) for r in range(args.first_rep, args.first_rep + args.reps)
            for t in args.tasks for c in args.conditions]
    done = [j for j in jobs if not args.overwrite and
            (workdir_for(args.root, args.model, *j) / "answer.md").exists()]
    jobs = [j for j in jobs if j not in done]
    print(f"{len(jobs)} runs with {args.model}, {args.jobs} at a time"
          + (f"; {len(done)} kept (already answered)" if done else ""), flush=True)
    for c, t, r in jobs:      # fault injection is not thread-safe: prepare everything first
        prepare(get_task(t), c, workdir_for(args.root, args.model, c, t, r))
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(lambda j: run_one(args.model, *j, root=args.root, max_turns=args.max_turns), jobs))


if __name__ == "__main__":
    main()
