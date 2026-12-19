"""Parse OpenFOAM logs (solver, blockMesh, checkMesh, setFields).

A finished run is not always a converged run: this module only extracts the
facts (residuals, continuity errors, Courant numbers, fatal errors, warnings);
the verdict is given by `checks.py`.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?|[-+]?nan|[-+]?inf"
_TIME = re.compile(r"^Time = (" + _NUM + r")s?\s*$")
_SOLVE = re.compile(r"Solving for (\w+), Initial residual = (" + _NUM + r"), Final residual = ("
                    + _NUM + r"), No Iterations (\d+)")
_CONT = re.compile(r"time step continuity errors : sum local = (" + _NUM + r"), global = (" + _NUM
                   + r"), cumulative = (" + _NUM + r")")
_COURANT = re.compile(r"^Courant Number mean: (" + _NUM + r") max: (" + _NUM + r")")
_INTERFACE_CO = re.compile(r"^Interface Courant Number mean: (" + _NUM + r") max: (" + _NUM + r")")
_EXEC = re.compile(r"ExecutionTime = (" + _NUM + r") s\s+ClockTime = (" + _NUM + r") s")
_BOUNDING = re.compile(r"^bounding (\w+), min: (" + _NUM + r")")
_CONVERGED = re.compile(r"(\w+) solution converged in (\d+) iterations")
_DELTAT = re.compile(r"^deltaT = (" + _NUM + r")")


@dataclass
class SolverLog:
    solver: str | None = None
    times: list[float] = field(default_factory=list)
    # field -> [(time, initial residual of the first solve in that time step)]
    residuals: dict[str, list[tuple[float, float]]] = field(default_factory=dict)
    linear_iterations: dict[str, list[int]] = field(default_factory=dict)
    continuity: list[tuple[float, float, float, float]] = field(default_factory=list)
    courant: list[tuple[float, float, float]] = field(default_factory=list)
    interface_courant: list[tuple[float, float, float]] = field(default_factory=list)
    delta_t: list[tuple[float, float]] = field(default_factory=list)
    bounding: dict[str, int] = field(default_factory=dict)
    converged_message: str | None = None
    converged_iterations: int | None = None
    end_reached: bool = False
    execution_time_s: float | None = None
    clock_time_s: float | None = None
    fatal_errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    floating_point_exception: bool = False
    nan_detected: bool = False
    tail: list[str] = field(default_factory=list)

    @property
    def last_time(self) -> float | None:
        return self.times[-1] if self.times else None

    def final_residuals(self) -> dict[str, float]:
        return {f: r[-1][1] for f, r in self.residuals.items() if r}


def _block(lines: list[str], i: int, max_lines: int = 14) -> str:
    """The error block that starts at line i (up to a blank line after 'From'/'in file')."""
    out = []
    for line in lines[i:i + max_lines]:
        if out and line.strip().startswith("FOAM exiting"):
            out.append(line.rstrip())
            break
        out.append(line.rstrip())
    return "\n".join(l for l in out if l.strip())


def parse_solver_log(path_or_text) -> SolverLog:
    text = Path(path_or_text).read_text(errors="replace") if isinstance(path_or_text, Path) \
        else str(path_or_text)
    lines = text.splitlines()
    log = SolverLog()
    m = re.search(r"^Exec\s*:\s*(\S+)", text, re.M)
    log.solver = m.group(1) if m else None
    time = 0.0
    seen: set[str] = set()
    for i, line in enumerate(lines):
        s = line.strip()
        if (m := _TIME.match(s)) is not None:
            time = float(m.group(1))
            log.times.append(time)
            seen = set()
        elif (m := _SOLVE.search(s)) is not None:
            name, r0 = m.group(1), float(m.group(2))
            if math.isnan(r0) or math.isinf(r0):
                log.nan_detected = True
            if name not in seen:  # first solve of this field in the time step
                log.residuals.setdefault(name, []).append((time, r0))
                log.linear_iterations.setdefault(name, []).append(int(m.group(4)))
                seen.add(name)
        elif (m := _CONT.search(s)) is not None:
            vals = tuple(float(x) for x in m.groups())
            if any(math.isnan(v) for v in vals):
                log.nan_detected = True
            log.continuity.append((time, *vals))
        elif (m := _INTERFACE_CO.match(s)) is not None:
            log.interface_courant.append((time, float(m.group(1)), float(m.group(2))))
        elif (m := _COURANT.match(s)) is not None:
            log.courant.append((time, float(m.group(1)), float(m.group(2))))
        elif (m := _DELTAT.match(s)) is not None:
            log.delta_t.append((time, float(m.group(1))))
        elif (m := _EXEC.search(s)) is not None:
            log.execution_time_s, log.clock_time_s = float(m.group(1)), float(m.group(2))
        elif (m := _BOUNDING.match(s)) is not None:
            log.bounding[m.group(1)] = log.bounding.get(m.group(1), 0) + 1
        elif (m := _CONVERGED.search(s)) is not None:
            log.converged_message = s
            log.converged_iterations = int(m.group(2))
        elif s == "End":
            log.end_reached = True
        elif "FOAM FATAL" in s:
            log.fatal_errors.append(_block(lines, i))
        elif "FOAM Warning" in s and len(log.warnings) < 20:
            log.warnings.append(" ".join(l.strip() for l in lines[i:i + 3] if l.strip()))
        elif "sigFpe::sigHandler" in s or (s.startswith("Floating point exception")
                                           and "trapping" not in s):
            log.floating_point_exception = True  # (the startup banner mentions "trapping")
    log.tail = [l.rstrip() for l in lines[-15:]]
    return log


def parse_checkmesh(text: str) -> dict:
    """Mesh size and quality from a checkMesh log."""
    def num(pattern, cast=float):
        m = re.search(pattern, text, re.M)
        return cast(m.group(1)) if m else None

    failed = re.findall(r"^\s*\*\*\*(.*)$", text, re.M)
    n_failed = num(r"Failed (\d+) mesh checks", int)
    return {
        "mesh_ok": "Mesh OK." in text,
        "cells": num(r"^\s*cells:\s+(\d+)", int),
        "faces": num(r"^\s*faces:\s+(\d+)", int),
        "points": num(r"^\s*points:\s+(\d+)", int),
        "max_non_orthogonality": num(r"Mesh non-orthogonality Max: (" + _NUM + ")"),
        "max_skewness": num(r"Max skewness = (" + _NUM + ")"),
        "max_aspect_ratio": num(r"Max aspect ratio = (" + _NUM + ")"),
        "failed_checks": [f.strip() for f in failed],
        "n_failed_checks": n_failed or 0,
        "fatal_errors": [_block(text.splitlines(), i) for i, l in enumerate(text.splitlines())
                         if "FOAM FATAL" in l],
    }


def fatal_errors(text: str) -> list[str]:
    lines = text.splitlines()
    return [_block(lines, i) for i, l in enumerate(lines) if "FOAM FATAL" in l]
