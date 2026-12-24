"""Mesh generation and solver runs."""
from __future__ import annotations

import re
import shutil
import time

from . import config, docker, history
from . import foamdict as fd
from .case import case_dir, _time_dirs
from .errors import FoamAgentError, FoamSyntaxError, FoamTimeoutError
from .logs import fatal_errors, parse_checkmesh, parse_solver_log
from .templates import TEMPLATES, load_meta

_APP = re.compile(r"^[A-Za-z][A-Za-z0-9]*Foam$")


def generate_mesh(name: str) -> dict:
    """Run blockMesh (and setFields or snappyHexMesh when the template needs them), then
    checkMesh."""
    path = case_dir(name)
    meta = load_meta(path)
    steps = TEMPLATES[meta["template"]].preprocess if meta.get("template") in TEMPLATES \
        else ["blockMesh"]
    if not (path / "system/blockMeshDict").exists():
        raise FoamAgentError("system/blockMeshDict is missing: restore it before meshing")
    # a step may carry options ("snappyHexMesh -overwrite"): its log is named after the utility
    steps = [(s.split()[0], s) for s in steps + ["checkMesh"]]
    script = "; ".join(f"{cmd} > log.{u} 2>&1; rc=$?; echo STEP {u} $rc; [ $rc -eq 0 ] || exit 0"
                       for u, cmd in steps)
    t0 = time.time()
    proc = docker.run(script, case=name, timeout=1800)
    status = dict(re.findall(r"STEP (\w+) (\d+)", proc.stdout))
    out: dict = {"case": name, "steps": {k: int(v) for k, v in status.items()}}
    failed = next((u for u, _ in steps if status.get(u) != "0"), None)
    if failed and failed != "checkMesh":
        log = path / f"log.{failed}"
        text = log.read_text(errors="replace") if log.exists() else proc.stderr
        out.update(ok=False, failed_step=failed, errors=fatal_errors(text) or text.splitlines()[-15:])
        history.record(name, "generate_mesh", ok=False, failed_step=failed)
        return out
    cm = parse_checkmesh((path / "log.checkMesh").read_text(errors="replace"))
    out.update(ok=cm["mesh_ok"], cells=cm["cells"], faces=cm["faces"], points=cm["points"],
               max_non_orthogonality=cm["max_non_orthogonality"],
               max_skewness=cm["max_skewness"], max_aspect_ratio=cm["max_aspect_ratio"],
               failed_checks=cm["failed_checks"],
               patches={k: v["type"] for k, v in fd.read_patches(path).items()},
               wall_time_s=round(time.time() - t0, 1))
    if cm["fatal_errors"]:
        out["errors"] = cm["fatal_errors"]
    history.record(name, "generate_mesh", ok=out["ok"], cells=out["cells"])
    out["next_step"] = "run_solver" if out["ok"] else "fix the mesh (see failed_checks)"
    return out


def _clean_results(path) -> None:
    start = "0"
    try:
        start = fd.get(fd.parse((path / "system/controlDict").read_text()), "startTime") or "0"
    except (FoamSyntaxError, FileNotFoundError):
        pass
    for t in _time_dirs(path):
        if float(t) != float(start):
            shutil.rmtree(path / t)
    for d in ["postProcessing", "VTK"] + [p.name for p in path.glob("processor*")]:
        if (path / d).exists():
            shutil.rmtree(path / d)


def attempts_without_convergence(name: str) -> int:
    """Runs of the case since it was created or since its last converged verdict (from the
    run history: CONVERGED and CONVERGED WITH WARNINGS both count as converged)."""
    n = 0
    for e in history.read(name):
        if e["action"] == "create_case" or (e["action"] == "check_convergence"
                                            and e.get("converged")):
            n = 0
        elif e["action"] == "run_solver":
            n += 1
    return n


def run_solver(name: str, timeout_s: float = 3600,
               max_attempts: int | None = config.MAX_ATTEMPTS) -> dict:
    """Run the solver named in system/controlDict (application). Previous results are removed.

    A run that completes is not necessarily converged: call check_convergence afterwards.
    Retries are bounded: after `max_attempts` runs without a converged result, the case is not
    run again (None removes the limit, for scripts; the MCP tool always applies it)."""
    path = case_dir(name)
    used = attempts_without_convergence(name)
    if max_attempts is not None and used >= max_attempts:
        history.record(name, "run_refused", attempts=used, max_attempts=max_attempts)
        raise FoamAgentError(
            f"run refused: case '{name}' was already run {used} times without a converged "
            f"result (limit: {max_attempts} attempts). Stop retrying and report to the user what "
            f"you tried (get_run_history), what the last check_convergence said, and what you "
            f"would try next. Make another attempt only if the user asks for it, in a new case "
            f"(create_case).")
    if not (path / "constant/polyMesh/faces").exists():
        raise FoamAgentError("there is no mesh: call generate_mesh first")
    try:
        app = fd.get(fd.parse((path / "system/controlDict").read_text()), "application")
    except FileNotFoundError:
        raise FoamAgentError("system/controlDict is missing") from None
    except FoamSyntaxError as exc:
        raise FoamAgentError(f"system/controlDict cannot be read: {exc}") from None
    if not app or not _APP.match(app):
        raise FoamAgentError(f"application {app!r} in controlDict is not a solver name")
    _clean_results(path)
    t0 = time.time()
    try:
        proc = docker.run(f"{app} > log.{app} 2>&1; echo RC $?", case=name, timeout=timeout_s)
    except FoamTimeoutError:      # the run took place: it counts as an attempt
        history.record(name, "run_solver", solver=app, status="timeout",
                       wall_time_s=round(time.time() - t0, 1))
        raise FoamTimeoutError(
            f"{app} was stopped after {timeout_s:.0f} s without reaching its end: use a coarser "
            f"mesh, fewer iterations or a shorter end time, and run again") from None
    wall = round(time.time() - t0, 1)
    m = re.search(r"RC (\d+)", proc.stdout)
    rc = int(m.group(1)) if m else proc.returncode
    logpath = path / f"log.{app}"
    log = parse_solver_log(logpath) if logpath.exists() else None
    out: dict = {"case": name, "solver": app, "returncode": rc, "wall_time_s": wall,
                 "attempt": used + 1, "max_attempts": max_attempts}
    if log is None:
        out.update(status="failed", errors=[proc.stderr[-1000:]])
    else:
        end_time = fd.to_float(fd.get(fd.parse((path / "system/controlDict").read_text()), "endTime"))
        crashed = rc != 0 or not log.end_reached or log.fatal_errors or log.floating_point_exception
        out.update(
            status="crashed" if crashed else "completed",
            end_reached=log.end_reached,
            last_time=log.last_time, end_time=end_time,
            time_steps=len(log.times),
            solver_reported_convergence=log.converged_message,
            execution_time_s=log.execution_time_s,
            final_residuals=log.final_residuals(),
            nan_detected=log.nan_detected,
            floating_point_exception=log.floating_point_exception,
            fatal_errors=log.fatal_errors,
            warnings=len(log.warnings),
            log_file=f"log.{app}",
        )
        if log.courant:
            out["max_courant"] = max(c[2] for c in log.courant)
        if crashed:
            out["log_tail"] = log.tail
        out["next_step"] = ("diagnose the error (read the log), fix the case, rerun" if crashed
                            else "check_convergence (completion is not convergence)")
    history.record(name, "run_solver", solver=app, status=out.get("status"),
                   last_time=out.get("last_time"), wall_time_s=wall)
    return out
