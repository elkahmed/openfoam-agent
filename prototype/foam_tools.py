"""First prototype of the OpenFOAM tool layer (no LLM yet).

Each function mirrors one tool from the project brief
(inspect_case, modify_case, generate_mesh, run_solver, analyze_log)
and returns plain Python data, so it can later be exposed to an LLM
as a function-calling tool or through an MCP server.

OpenFOAM runs inside the Docker image opencfd/openfoam-default:2406;
cases live on the host under ./runs and are mounted into the container.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

IMAGE = "opencfd/openfoam-default:2406"
RUNS = Path(__file__).resolve().parent / "runs"
TUTORIAL = "$FOAM_TUTORIALS/incompressible/simpleFoam/pitzDaily"


def _foam(case: str, command: str, timeout: int = 1800) -> subprocess.CompletedProcess:
    """Run a shell command inside the OpenFOAM container, in runs/<case>.

    The image's entrypoint (/openfoam/run) changes to $HOME, so `docker -w`
    is ignored: we cd explicitly instead.
    """
    RUNS.mkdir(exist_ok=True)
    return subprocess.run(
        ["docker", "run", "--rm", "-v", f"{RUNS}:/runs",
         IMAGE, "bash", "-c", f"cd /runs/{case} && {command}"],
        capture_output=True, text=True, timeout=timeout,
    )


def create_case(case: str, tutorial: str = TUTORIAL) -> Path:
    """Copy a tutorial case into runs/<case> (replaces any previous copy)."""
    RUNS.mkdir(exist_ok=True)
    subprocess.run(
        ["docker", "run", "--rm", "-v", f"{RUNS}:/runs", IMAGE, "bash", "-c",
         f"rm -rf /runs/{case} && cp -r {tutorial} /runs/{case}"],
        check=True, capture_output=True, text=True,
    )
    return RUNS / case


def inspect_case(case: str) -> dict:
    """List the case files and read key settings (inlet velocity, endTime)."""
    root = RUNS / case
    files = {d: sorted(p.name for p in (root / d).iterdir())
             for d in ("0", "constant", "system") if (root / d).is_dir()}
    u_text = (root / "0" / "U").read_text()
    inlet = re.search(r"inlet\s*\{[^}]*value\s+uniform\s+\(([^)]*)\)", u_text)
    end = re.search(r"^endTime\s+(\S+);", (root / "system" / "controlDict").read_text(), re.M)
    return {
        "files": files,
        "inlet_velocity": [float(v) for v in inlet.group(1).split()] if inlet else None,
        "endTime": float(end.group(1)) if end else None,
    }


def modify_case(case: str, inlet_velocity: float) -> dict:
    """Set a uniform inlet velocity (m/s, x-direction) in 0/U."""
    path = RUNS / case / "0" / "U"
    text = path.read_text()
    new, n = re.subn(
        r"(inlet\s*\{[^}]*value\s+uniform\s+)\([^)]*\)",
        rf"\g<1>({inlet_velocity:g} 0 0)", text, count=1,
    )
    if n != 1:
        raise ValueError("inlet patch with a uniform value not found in 0/U")
    path.write_text(new)
    return inspect_case(case)


def generate_mesh(case: str) -> dict:
    """blockMesh + checkMesh; returns cell count and whether the mesh is OK."""
    proc = _foam(case, "blockMesh > log.blockMesh 2>&1 && checkMesh > log.checkMesh 2>&1")
    log = (RUNS / case / "log.checkMesh").read_text() if (RUNS / case / "log.checkMesh").exists() else ""
    cells = re.search(r"^\s*cells:\s+(\d+)", log, re.M)
    return {
        "ok": proc.returncode == 0 and "Mesh OK." in log,
        "cells": int(cells.group(1)) if cells else None,
        "failed_checks": re.findall(r"\*\*\*(.*)", log),
    }


def run_solver(case: str, solver: str = "simpleFoam") -> dict:
    """Run the solver, writing log.<solver>; returns the exit status."""
    proc = _foam(case, f"{solver} > log.{solver} 2>&1")
    return {"solver": solver, "returncode": proc.returncode}


def analyze_log(case: str, solver: str = "simpleFoam") -> dict:
    """Parse residuals, continuity errors and convergence from the solver log."""
    log = (RUNS / case / f"log.{solver}").read_text()
    residuals: dict[str, list[tuple[int, float]]] = {}
    continuity: list[float] = []
    it = 0
    for line in log.splitlines():
        if m := re.match(r"^Time = (\d+)", line):
            it = int(m.group(1))
        elif m := re.search(r"Solving for (\w+), Initial residual = ([\d.eE+-]+)", line):
            residuals.setdefault(m.group(1), []).append((it, float(m.group(2))))
        elif m := re.search(r"continuity errors : sum local = ([\d.eE+-]+)", line):
            continuity.append(float(m.group(1)))
    conv = re.search(r"converged in (\d+) iterations", log)
    exec_time = re.findall(r"ExecutionTime = ([\d.]+) s", log)
    errors = re.findall(r"FOAM FATAL.*", log)
    return {
        "converged": conv is not None,
        "iterations": int(conv.group(1)) if conv else it,
        "final_residuals": {k: v[-1][1] for k, v in residuals.items()},
        "final_continuity_error": continuity[-1] if continuity else None,
        "execution_time_s": float(exec_time[-1]) if exec_time else None,
        "fatal_errors": errors,
        "residual_history": residuals,
    }


def check_mass_balance(case: str, inlet: str = "inlet", outlet: str = "outlet") -> dict:
    """Compare volumetric flow through inlet and outlet at the latest time."""
    funcs = f"(flowRatePatch(name={inlet}) flowRatePatch(name={outlet}))"
    out = _foam(case, f"postProcess -latestTime -funcs '{funcs}' 2>&1").stdout
    flux = {m.group(1): float(m.group(2))
            for m in re.finditer(r"sum\((\w+)\) of phi = ([\d.eE+-]+)", out)}
    q_in, q_out = -flux.get(inlet, float("nan")), flux.get(outlet, float("nan"))
    return {"inflow_m3s": q_in, "outflow_m3s": q_out,
            "imbalance_pct": 100 * abs(q_in - q_out) / abs(q_in)}


def write_cell_centres(case: str) -> None:
    """Write cell-centre coordinates for the latest time (for plotting)."""
    _foam(case, "postProcess -func writeCellCentres -latestTime > log.cellCentres 2>&1")
