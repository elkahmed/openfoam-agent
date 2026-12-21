"""Run OpenAI's Codex CLI headless on benchmark tasks, as benchmark/run.py runs Claude Code.

    python -m benchmark.run_codex --conditions baseline mcp --reps 1

Same tasks, same prompt, same workspaces and records as benchmark/run.py, so that the grader
works unchanged. What differs is the agent:
  - Codex runs in its own sandbox ("workspace-write"): it may write only in its workspace
    and the temporary folder, with network access so that it can reach Docker;
  - no web search, no apps, browser, computer use, image generation, plugins or sub-agents,
    and a Codex home of its own (no user configuration, memories or skills);
  - with the MCP server, the server is given with `-c mcp_servers.openfoam...`; its tools are
    approved in advance (otherwise Codex refuses every call, since nobody can approve it) and
    a call may last up to an hour (Codex's default limit is 60 s);
  - the Skill is the same SKILL.md as for Claude Code, in .agents/skills/, where Codex finds
    skills (Claude Code reads .claude/skills/).
Each record gets transcript.jsonl (Codex's --json events), answer.md (its last message) and
run_meta.json (command, timing, tokens). Codex reports tokens, not a cost.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .workspace import (PYTHON, ROOT, TASKS, WITH_MCP, WITH_SKILL, get_task, preamble, prepare,
                        workspace_name, write_record)

CODEX = os.environ.get("CODEX_BIN", "codex")
DEFAULT_ROOT = Path("/private/tmp/openfoam_bench_codex")
#: set when a run reports the account's usage limit: no new run starts after it
LIMIT_REACHED = threading.Event()
LABEL = "codex"                    # the runs' folder, as "haiku" or "sonnet" for Claude Code
CONDITIONS = ("baseline", "mcp", "mcp_only", "skill_only")
DISABLED = ("apps", "browser_use", "browser_use_external", "computer_use", "image_generation",
            "plugins", "remote_plugin", "goals", "hooks")


def codex_home(home: Path) -> Path:
    """A Codex home with nothing but the login: no configuration, memories or user skills."""
    home.mkdir(parents=True, exist_ok=True)
    auth = home / "auth.json"
    try:
        auth.symlink_to(Path.home() / ".codex" / "auth.json")
    except FileExistsError:
        pass
    return home


def codex_version() -> str:
    try:
        return subprocess.run([CODEX, "--version"], capture_output=True, text=True,
                              timeout=60).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"


def configure(condition: str, workdir: Path) -> None:
    """Turn the Claude Code configuration that workspace.prepare wrote into Codex's."""
    claude = workdir / ".claude"
    if condition in WITH_SKILL:
        dest = workdir / ".agents" / "skills"
        dest.mkdir(parents=True)
        shutil.copytree(claude / "skills" / "openfoam-cfd", dest / "openfoam-cfd")
    shutil.rmtree(claude, ignore_errors=True)
    (workdir / "mcp.json").unlink(missing_ok=True)


def command(model: str, effort: str, prompt: str, condition: str, workdir: Path,
            answer: Path) -> list[str]:
    cmd = [CODEX, "exec", "--json", "--ephemeral", "--skip-git-repo-check", "--ignore-rules",
           "--no-subagents", "-s", "workspace-write", "-C", str(workdir), "-o", str(answer),
           "-m", model, "-c", f"model_reasoning_effort={effort}",
           "-c", "approval_policy=never", "-c", "web_search=disabled",
           "-c", "sandbox_workspace_write.network_access=true"]
    for feature in DISABLED:
        cmd += ["--disable", feature]
    if condition in WITH_MCP:
        server = "mcp_servers.openfoam"
        env = {"OPENFOAM_AGENT_RUNS": str(workdir / "runs"), "PYTHONPATH": str(ROOT)}
        cmd += ["-c", f"{server}.command={json.dumps(PYTHON)}",
                "-c", f'{server}.args=["-m", "openfoam_agent.server"]',
                "-c", f"{server}.env={{{', '.join(f'{k}={json.dumps(v)}' for k, v in env.items())}}}",
                "-c", f'{server}.default_tools_approval_mode="approve"',   # else refused
                "-c", f"{server}.startup_timeout_sec=120",
                "-c", f"{server}.tool_timeout_sec=3600"]
    return cmd + [prompt]


def record_for(root: Path, model: str, condition: str, task_id: str, rep: int) -> Path:
    return root / model / condition / task_id / f"rep{rep}"


def workspace_for(root: Path, model: str, condition: str, task_id: str, rep: int) -> Path:
    return root.with_name(root.name + "_ws") / model / workspace_name(model, condition, task_id, rep)


def summary(events: Path) -> dict:
    """Tokens, turns and tool calls from Codex's --json events."""
    usage: dict = {}
    turns = calls = 0
    for line in events.read_text().splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "turn.completed":
            turns += 1
            for k, v in (ev.get("usage") or {}).items():
                usage[k] = usage.get(k, 0) + (v or 0)
        elif ev.get("type") == "item.completed" and (ev.get("item") or {}).get("type") in (
                "command_execution", "mcp_tool_call"):
            calls += 1
    return {"usage": usage, "num_turns": turns, "tool_calls": calls}


def run_one(model: str, effort: str, condition: str, task_id: str, rep: int, root: Path,
            timeout_s: int = 3600) -> dict | None:
    if LIMIT_REACHED.is_set():
        return None
    task = get_task(task_id)
    workdir = workspace_for(root, LABEL, condition, task_id, rep)
    record = record_for(root, LABEL, condition, task_id, rep)
    prompt = preamble(workdir) + task["prompt"]
    answer = record / "answer.md"
    cmd = command(model, effort, prompt, condition, workdir, answer)
    t0 = time.time()
    meta = {"agent": "codex", "model": model, "reasoning_effort": effort, "condition": condition,
            "task": task_id, "rep": rep, "codex_version": codex_version(),
            "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "prompt": prompt,
            "command": cmd[:-1] + ["<prompt>"], "workspace": str(workdir)}
    env = dict(os.environ, CODEX_HOME=str(root.with_name(root.name + "_home")))
    with open(record / "transcript.jsonl", "w") as out:
        # its own process group, so that a timeout also stops what the agent started
        proc = subprocess.Popen(cmd, cwd=workdir, stdin=subprocess.DEVNULL, stdout=out,
                                stderr=subprocess.PIPE, text=True, env=env,
                                start_new_session=True)     # codex exec reads a piped stdin
        try:
            _, err = proc.communicate(timeout=timeout_s)
            meta["exit_code"], meta["stderr"] = proc.returncode, err[-2000:]
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate()
            meta["exit_code"], meta["timeout"] = None, True
    meta["wall_time_s"] = round(time.time() - t0, 1)
    meta.update(summary(record / "transcript.jsonl"))
    if "hit your usage limit" in (record / "transcript.jsonl").read_text():
        LIMIT_REACHED.set()               # not the agent's failure: run it again later
        meta["usage_limit"] = True
        answer.unlink(missing_ok=True)
    if not answer.exists():
        answer.write_text("")
    (record / "run_meta.json").write_text(json.dumps(meta, indent=1))
    print(f"[{time.strftime('%H:%M:%S')}] codex {condition} {task_id} rep{rep}: "
          f"{meta['wall_time_s']} s, tokens {meta['usage'].get('input_tokens')} in / "
          f"{meta['usage'].get('output_tokens')} out, turns {meta['num_turns']}, "
          f"exit {meta.get('exit_code')}", flush=True)
    return meta


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="gpt-6.2-sol", help="Codex model")
    ap.add_argument("--effort", default="medium", help="model_reasoning_effort")
    ap.add_argument("--conditions", nargs="+", default=["baseline", "mcp"], choices=CONDITIONS)
    ap.add_argument("--tasks", nargs="+", default=[t["id"] for t in TASKS])
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--first-rep", type=int, default=1)
    ap.add_argument("-j", "--jobs", type=int, default=3)
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    ap.add_argument("--overwrite", action="store_true", help="run again runs that have an answer")
    args = ap.parse_args(argv)
    label = LABEL
    jobs = [(c, t, r) for t in args.tasks for c in args.conditions
            for r in range(args.first_rep, args.first_rep + args.reps)]
    if not args.overwrite:
        jobs = [j for j in jobs if not (record_for(args.root, label, *j) / "answer.md").exists()
                or not (record_for(args.root, label, *j) / "answer.md").read_text().strip()]
    for c, t, r in jobs:
        task = get_task(t)
        work = workspace_for(args.root, label, c, t, r)
        prepare(task, c, work)
        configure(c, work)
        record = record_for(args.root, label, c, t, r)
        for f in ("transcript.jsonl", "answer.md", "run_meta.json", "grade.json"):
            (record / f).unlink(missing_ok=True)
        write_record(record, task, c, work)
    codex_home(args.root.with_name(args.root.name + "_home"))   # once, before the runs start
    print(f"{len(jobs)} runs with codex ({args.model}, {args.effort}), {args.jobs} at a time",
          flush=True)
    with ThreadPoolExecutor(args.jobs) as ex:
        list(ex.map(lambda j: run_one(args.model, args.effort, *j, args.root), jobs))
    if LIMIT_REACHED.is_set():
        raise SystemExit("usage limit reached: run the same command again later")


if __name__ == "__main__":
    main()
