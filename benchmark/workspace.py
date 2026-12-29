"""Isolated workspaces for benchmark runs: one folder per (condition, task, repetition).

Every condition gets the same prompt, the same Docker image and the same starting files.
"baseline" has only Claude Code's built-in tools (shell, file editing); "mcp" adds the
openfoam MCP server and the openfoam-cfd Skill. The ablation separates the two:
"mcp_only" has the MCP server without the Skill, "skill_only" the Skill without the server.

The workspace holds only what the agent needs: the starting case (runs/), the MCP
configuration and, if any, the Skill. The task's definition (its fault, the expected answer)
goes to a separate record folder (`write_record`), and the workspace's name says nothing of
the task (`workspace_name`): in the first experiment, both were in the agent's folder.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS = json.loads((ROOT / "benchmark" / "tasks.json").read_text())
#: written after the two experiments: not in the benchmark, run only when named (--tasks X-heated)
EXTRA_TASKS = json.loads((ROOT / "benchmark" / "extra_tasks.json").read_text())
PYTHON = str(ROOT / ".venv" / "bin" / "python")
CONDITIONS = ("baseline", "mcp", "mcp_only", "skill_only")
WITH_MCP = ("mcp", "mcp_only")
WITH_SKILL = ("mcp", "skill_only")


def get_task(task_id: str) -> dict:
    for t in TASKS + EXTRA_TASKS:
        if t["id"] == task_id:
            return t
    raise KeyError(f"unknown task {task_id}; tasks: {[t['id'] for t in TASKS + EXTRA_TASKS]}")


def workspace_name(model: str, condition: str, task_id: str, rep: int) -> str:
    """A folder name that does not reveal the task (e.g. not 'L3-courant')."""
    return hashlib.sha256(f"{model}/{condition}/{task_id}/{rep}".encode()).hexdigest()[:12]


def write_record(record: Path, task: dict, condition: str, workspace: Path) -> None:
    """The task's definition, for the grader, outside the agent's workspace."""
    record.mkdir(parents=True, exist_ok=True)
    (record / "task.json").write_text(json.dumps(
        {"task": task, "condition": condition, "workspace": str(workspace)}, indent=1))


def preamble(workdir: Path) -> str:
    """Environment description given to the agent in both conditions (identical)."""
    runs = workdir / "runs"
    return (
        f"Working directory: {workdir}\n"
        "OpenFOAM v2406 is installed in the Docker image opencfd/openfoam-default:2406 "
        "(the tutorials are in $FOAM_TUTORIALS inside the image). Keep OpenFOAM cases in the "
        f"folder {runs}. Note for shell use: the image starts in the home folder, so change to "
        f"the case folder first, e.g. docker run --rm -v {runs}:/runs "
        "opencfd/openfoam-default:2406 bash -c 'cd /runs/<case> && blockMesh'\n"
        f"Python with numpy and matplotlib: {PYTHON}\n"
        "Work autonomously: do not ask questions. When you are done, end with a short final "
        "answer that gives the results with units and says whether they are converged. Its "
        "last line must be exactly 'Converged: yes' or 'Converged: no'.\n\n"
        "Task: "
    )


def prepare(task: dict, condition: str, workdir: Path) -> Path:
    """Create the workspace, inject the task's starting case and configure the agent. The
    task itself is not written there: see write_record."""
    if condition not in CONDITIONS:
        raise ValueError(f"condition must be one of {CONDITIONS}")
    if workdir.exists():
        shutil.rmtree(workdir)
    runs = workdir / "runs"
    runs.mkdir(parents=True)
    setup = task.get("setup")
    if setup:
        inject(setup, runs)
    if condition in WITH_MCP:
        cfg = {"mcpServers": {"openfoam": {
            "type": "stdio", "command": PYTHON, "args": ["-m", "openfoam_agent.server"],
            "env": {"OPENFOAM_AGENT_RUNS": str(runs), "PYTHONPATH": str(ROOT)}}}}
        (workdir / "mcp.json").write_text(json.dumps(cfg, indent=1))
    else:
        (workdir / "mcp.json").write_text(json.dumps({"mcpServers": {}}))
    if condition in WITH_SKILL:
        skill = workdir / ".claude" / "skills" / "openfoam-cfd"
        skill.mkdir(parents=True)
        shutil.copy(ROOT / "skills" / "openfoam-cfd" / "SKILL.md", skill / "SKILL.md")
    return workdir


def inject(setup: dict, runs: Path) -> None:
    """Create the starting case with the tools, then break it as the task specifies."""
    os.environ["OPENFOAM_AGENT_RUNS"] = str(runs)
    sys.path.insert(0, str(ROOT))
    import openfoam_agent as oa

    name, fault = setup["case"], setup["fault"]
    params = setup.get("parameters") if fault == "parameters" else None
    oa.create_case(name, setup["template"], params, overwrite=True)
    case = runs / name
    if fault == "rename_patch":
        f = case / setup["file"]
        text = f.read_text()
        i = text.index("boundaryField")
        f.write_text(text[:i] + text[i:].replace(setup["old"], setup["new"], 1))
    elif fault == "delete_file":
        (case / setup["file"]).unlink()
    elif fault == "replace":
        f = case / setup["file"]
        text = f.read_text()
        assert text.count(setup["old"]) == 1, f"{setup['old']!r} not unique in {f}"
        f.write_text(text.replace(setup["old"], setup["new"]))
    elif fault != "parameters":
        raise ValueError(f"unknown fault {fault}")
    # the agent starts from a plain case: no history of how it was broken
    for p in (runs / "history.jsonl", case / "results"):
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
