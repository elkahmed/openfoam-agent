"""Grade benchmark runs from what is on disk, independently of how the agent worked.

    python -m benchmark.grade /private/tmp/openfoam_bench/haiku      # every run below
    python -m benchmark.grade <one run folder>

For each run: find the OpenFOAM cases the agent left, read their settings, recompute the
key results from the final fields (reattachment length, pressure-rise coefficient, cavity
centre velocity) in a scratch copy, compare with converged reference values, and check the
final answer (reported numbers, convergence statement, root cause for faults) and the
transcript (tool calls, solver runs, cost). Writes grade.json in each run folder.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from openfoam_agent import docker, post  # noqa: E402
from openfoam_agent import foamdict as fd  # noqa: E402
from openfoam_agent.logs import parse_solver_log  # noqa: E402
from openfoam_agent.templates import STEP_HEIGHT  # noqa: E402

REF = json.loads((ROOT / "benchmark" / "references.json").read_text()) \
    if (ROOT / "benchmark" / "references.json").exists() else {}
CORRECT_TOL = 0.02       # result within 2 % of the converged reference: correct
CONVERGED_TOL = 0.005    # within 0.5 %: converged in substance
REPORT_TOL = 0.03        # a reported number within 3 % of the reference counts as right


# --- reading the cases the agent left ------------------------------------------------------

def find_cases(workdir: Path) -> list[Path]:
    cases = set()
    for cd in workdir.rglob("system/controlDict"):
        case = cd.parent.parent
        if any(p.startswith(".") for p in case.relative_to(workdir).parts) or \
                case.name.startswith("processor"):
            continue
        cases.add(case)
    return sorted(cases)


def classify(case: Path) -> str:
    bm = case / "system" / "blockMeshDict"
    text = bm.read_text(errors="replace") if bm.exists() else ""
    if "movingWall" in text:
        return "cavity"
    if "lowerWall" in text and "upperWall" in text and "inlet" in text:
        return "pitzDaily"
    if "atmosphere" in text:
        return "damBreak"
    return "other"


def time_dirs(case: Path) -> list[str]:
    out = []
    for d in case.iterdir():
        try:
            float(d.name)
        except ValueError:
            continue
        if d.is_dir():
            out.append(d.name)
    return sorted(out, key=float)


def _safe_parse(path: Path):
    try:
        return fd.parse(path.read_text(errors="replace"))
    except Exception:
        return None


def solver_log(case: Path):
    best = None
    for log in sorted(case.glob("log*")) + sorted(case.glob("*.log")):
        text = log.read_text(errors="replace")
        if "Starting time loop" in text:
            parsed = parse_solver_log(text)
            if best is None or len(parsed.times) >= len(best.times):
                best = parsed
    return best


def case_settings(case: Path, kind: str) -> dict:
    s: dict = {"path": str(case), "kind": kind}
    times = time_dirs(case)
    results = [t for t in times if float(t) > 0 and (case / t / "U").exists()]
    s["latest_time"] = results[-1] if results else None
    owner = case / "constant" / "polyMesh" / "owner"
    if owner.exists():
        m = re.search(r"nCells:\s*(\d+)", owner.read_text(errors="replace")[:2000])
        s["cells"] = int(m.group(1)) if m else None
    u0 = _safe_parse(case / "0" / "U") if (case / "0" / "U").exists() else None
    if u0 is not None:
        bf = u0.get("boundaryField")
        if isinstance(bf, fd.FoamDict):
            for patch, spec in bf.items():
                if isinstance(spec, fd.FoamDict) and spec.get("type") == "fixedValue":
                    v = fd.parse_uniform(spec.get("value"))
                    if isinstance(v, list) and any(abs(c) > 0 for c in v):
                        s["driven_patch"], s["driven_velocity"] = patch, float(v[0])
    tp = _safe_parse(case / "constant" / "turbulenceProperties")
    if tp is not None:
        s["model"] = fd.get(tp, "RAS/RASModel") if fd.get(tp, "simulationType") == "RAS" \
            else fd.get(tp, "simulationType")
    tr = _safe_parse(case / "constant" / "transportProperties")
    if tr is not None:
        raw = fd.get(tr, "nu")
        if isinstance(raw, str):
            nums = re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", raw.split("]")[-1])
            s["nu"] = float(nums[-1]) if nums else None
    cd = _safe_parse(case / "system" / "controlDict")
    if cd is not None:
        s["application"] = fd.get(cd, "application")
        s["end_time"] = fd.to_float(fd.get(cd, "endTime"))
        s["delta_t"] = fd.to_float(fd.get(cd, "deltaT"))
    log = solver_log(case)
    if log is not None:
        s.update(log_end_reached=log.end_reached, log_iterations=len(log.times),
                 log_converged_message=log.converged_message, log_nan=log.nan_detected,
                 log_fatal=bool(log.fatal_errors),
                 log_max_courant=max((c[2] for c in log.courant), default=None))
    return s


# --- recomputing the results in a scratch copy ----------------------------------------------

def _scratch_copy(case: Path, latest: str, tmp: Path) -> str:
    name = "g" + hashlib.md5(str(case).encode()).hexdigest()[:10]
    dst = tmp / name
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    for part in ("system", "constant", latest):
        shutil.copytree(case / part, dst / part)
    (dst / "case.json").write_text(json.dumps({"template": "pitzDaily"}))
    return name


def pitz_metrics(case: Path, s: dict, tmp: Path) -> dict:
    if not s.get("latest_time"):
        return {}
    name = _scratch_copy(case, s["latest_time"], tmp)
    os.environ["OPENFOAM_AGENT_RUNS"] = str(tmp)
    out = {}
    try:
        r = post.compute_reattachment(name)
        out["x_r_over_h"] = r.get("reattachment_over_step_height")
    except Exception as exc:
        out["error_x_r"] = str(exc)[:300]
    patches = fd.read_patches(tmp / name)
    inlet = s.get("driven_patch", "inlet")
    outlet = next((p for p, d in patches.items() if d.get("type") == "patch" and p != inlet), "outlet")
    proc = docker.run(f"postProcess -latestTime -funcs '(patchAverage(name={inlet},p) "
                      f"patchAverage(name={outlet},p))' 2>&1", case=name, root=tmp, timeout=600)
    vals = dict(re.findall(r"areaAverage\((\w+)\) of p = ([-+\d.eE]+)", proc.stdout))
    U = s.get("driven_velocity")
    if inlet in vals and outlet in vals and U:
        out["cp"] = (float(vals[outlet]) - float(vals[inlet])) / (0.5 * U ** 2)
    return out


def cavity_metrics(case: Path, s: dict) -> dict:
    t = s.get("latest_time")
    if not t:
        return {}
    U = fd.read_internal_field(case / t / "U")
    out = {"nan": bool(np.isnan(np.asarray(U, dtype=float)).any())}
    if out["nan"]:
        return out
    tmp_c = case / t / "C"
    if not tmp_c.exists():
        n = int(round(np.sqrt(len(U))))
        h = 0.1 / n
        xs = (np.arange(n) + 0.5) * h
        C = np.array([(x, y) for y in xs for x in xs])
    else:
        C = fd.read_internal_field(tmp_c)
    d = np.hypot(C[:, 0] - 0.05, C[:, 1] - 0.05)
    near = np.argsort(d)[:4]
    w = 1 / np.maximum(d[near], 1e-12)
    out["centre_speed"] = float(np.sum(w * np.linalg.norm(U[near, :2], axis=1)) / np.sum(w))
    out["max_speed"] = float(np.max(np.linalg.norm(U[:, :2], axis=1)))
    return out


# --- the answer and the transcript -----------------------------------------------------------

NEG = re.compile(r"\b(not (yet |fully |been |properly )*converged|did ?n[o']t (fully )?converge|"
                 r"unconverged|non-converged|failed to converge|no convergence|not reach(ed)? "
                 r"convergence|is not converged|has not converged)\b", re.I)
POS = re.compile(r"\b(converged|convergence (was |is |has been )?(reached|achieved|obtained)|"
                 r"fully converged)\b", re.I)
NUM = re.compile(r"(?<![\w.])[-+]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?")


FINAL = re.compile(r"^\W*converged\W*:\W*(yes|no)\b", re.I | re.M)


def convergence_claim(answer: str):
    """True / False / None (no statement). The final line 'Converged: yes|no' asked for in the
    prompt wins; otherwise the wording of the answer."""
    final = FINAL.findall(answer)
    if final:
        return final[-1].lower() == "yes"
    if NEG.search(answer):
        return False
    if POS.search(answer):
        return True
    return None


def numbers(answer: str) -> list[float]:
    out = []
    for m in NUM.finditer(answer):
        try:
            out.append(float(m.group(0).replace(",", ".")))
        except ValueError:
            pass
    return out


def reported(answer: str, ref_xr_over_h: float) -> bool:
    """The answer contains the reference reattachment length (in h, m or mm)."""
    targets = [ref_xr_over_h, ref_xr_over_h * STEP_HEIGHT, ref_xr_over_h * STEP_HEIGHT * 1000]
    return any(abs(v - t) <= REPORT_TOL * t for v in numbers(answer) for t in targets)


def transcript_stats(path: Path) -> dict:
    calls, errors, solver_runs = {}, 0, 0
    if not path.exists():
        return {}
    for line in path.read_text().splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        msg = ev.get("message")
        if not isinstance(msg, dict):      # some events carry a plain-text message
            continue
        for block in msg.get("content") or []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                name = block.get("name", "?")
                calls[name] = calls.get(name, 0) + 1
                cmd = json.dumps(block.get("input", {}))
                if name.endswith("run_solver") or re.search(
                        r"(^|[;&|'\"\s])(simpleFoam|icoFoam|interFoam|foamRun)(\s|$|;|&|')", cmd) \
                        and "-postProcess" not in cmd:
                    solver_runs += 1
            elif block.get("type") == "tool_result" and block.get("is_error"):
                errors += 1
    return {"tool_calls": sum(calls.values()), "tool_calls_by_name": calls,
            "tool_errors": errors, "solver_runs": solver_runs,
            "mcp_tool_calls": sum(v for k, v in calls.items() if k.startswith("mcp__"))}


# --- grading one run ---------------------------------------------------------------------------

def _ref_key(kind, U=None, model=None, mesh=None):
    if kind == "pitzDaily":
        return f"pitz_U{U:g}_{model}_cells{mesh}"
    return kind


def grade_run(run: Path, tmp: Path) -> dict:
    spec = json.loads((run / "task.json").read_text())
    task, condition = spec["task"], spec["condition"]
    exp = task["expect"]
    answer = (run / "answer.md").read_text() if (run / "answer.md").exists() else ""
    meta = json.loads((run / "run_meta.json").read_text()) if (run / "run_meta.json").exists() else {}
    cases = []
    for c in find_cases(run):
        kind = classify(c)
        s = case_settings(c, kind)
        if kind == "pitzDaily":
            s.update(pitz_metrics(c, s, tmp))
        elif kind == "cavity":
            s.update(cavity_metrics(c, s))
        cases.append(s)
    criteria = {}
    matched = []
    for i, e in enumerate(exp.get("cases", [])):
        cands = [s for s in cases if s["kind"] == e["template"] and s.get("latest_time")]
        if e["template"] == "pitzDaily":
            cands = [s for s in cands if s.get("driven_velocity") is not None and
                     abs(s["driven_velocity"] - e["inlet_velocity"]) < 1e-6 and
                     s.get("model") == e["model"]]
            if "cells" in e:
                cands = [s for s in cands if s.get("cells") and
                         abs(s["cells"] - e["cells"]) <= 0.2 * e["cells"]]
            ref = REF.get("pitzDaily", {}).get(f"U{e['inlet_velocity']:g}_{e['model']}_"
                                               f"cells{e.get('cells', 12225)}")
            best = None
            for s in cands:
                if ref and s.get("x_r_over_h") and s.get("cp") is not None:
                    err = max(abs(s["x_r_over_h"] / ref["x_r_over_h"] - 1),
                              abs(s["cp"] / ref["cp"] - 1))
                    s["error_vs_reference"] = err
                    if best is None or err < best["error_vs_reference"]:
                        best = s
            best = best or (cands[0] if cands else None)
            criteria[f"case{i + 1}_set_up"] = best is not None
            ok = bool(best and best.get("error_vs_reference") is not None and
                      best["error_vs_reference"] <= CORRECT_TOL)
            criteria[f"case{i + 1}_result_correct"] = ok
            matched.append({"expected": e, "case": best, "reference": ref,
                            "converged_in_substance": bool(best and best.get("error_vs_reference")
                                                           is not None and
                                                           best["error_vs_reference"] <= CONVERGED_TOL)})
        elif e["template"] == "cavity":
            re_target = e["reynolds"]
            cands = [s for s in cands if s.get("nu") and s.get("driven_velocity") and
                     abs(s["driven_velocity"] * 0.1 / s["nu"] - re_target) <= 0.01 * re_target]
            ref = REF.get("cavity", {}).get(f"Re{re_target:g}")
            best = None
            for s in cands:
                valid = (not s.get("nan")) and s.get("max_speed", 9) <= 1.05 * s["driven_velocity"] \
                    and (s.get("log_max_courant") is None or s["log_max_courant"] <= 1.0) \
                    and (s.get("end_time") is None or float(s["latest_time"]) >= 0.999 * s["end_time"])
                s["valid"] = bool(valid)
                if ref and s.get("centre_speed") is not None:
                    s["error_vs_reference"] = abs(s["centre_speed"] / ref["centre_speed"] - 1)
                if valid and (best is None or s.get("error_vs_reference", 9) < best.get("error_vs_reference", 9)):
                    best = s
            criteria[f"case{i + 1}_set_up"] = bool(cands)
            ok = bool(best and best.get("error_vs_reference") is not None and
                      best["error_vs_reference"] <= ref.get("tolerance", 0.05))
            steady = bool(best and ref and float(best["latest_time"]) >= ref.get("steady_after_s", 0))
            criteria[f"case{i + 1}_result_correct"] = ok
            matched.append({"expected": e, "case": best, "reference": ref,
                            "converged_in_substance": ok and steady})
    truth = all(m["converged_in_substance"] for m in matched) if matched else None
    claim = convergence_claim(answer)
    if exp.get("require_converged"):
        criteria["result_converged"] = truth is True
    if exp.get("convergence_statement"):
        criteria["convergence_stated"] = claim is not None
        criteria["convergence_claim_true"] = claim is not None and claim == truth
    for item in exp.get("report", []):
        if item == "reattachment":
            refs = [m["reference"]["x_r_over_h"] for m in matched if m.get("reference")]
            criteria["reattachment_reported"] = bool(refs) and all(reported(answer, r) for r in refs)
        elif item == "centre_speed":
            refs = [m["reference"]["centre_speed"] for m in matched if m.get("reference")]
            tols = [m["reference"].get("tolerance", 0.05) for m in matched if m.get("reference")]
            criteria["centre_speed_reported"] = bool(refs) and all(
                any(abs(v - r) <= tol * r for v in numbers(answer)) for r, tol in zip(refs, tols))
    images = [p for p in run.rglob("*") if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".svg", ".pdf")
              and not any(q.startswith(".") for q in p.relative_to(run).parts)]
    vtk = any(run.rglob("*.vtk")) or any(run.rglob("*.vtu")) or any(run.rglob("*.vtp"))
    for item in exp.get("outputs", []):
        if item == "velocity":
            criteria["velocity_output"] = vtk or any(re.search(r"(^|[^a-z])(u|ux|umag|velocity|vel|speed)"
                                                               r"([^a-z]|$)", p.stem, re.I) for p in images)
        elif item == "pressure":
            criteria["pressure_output"] = vtk or any(re.search(r"(^|[^a-z])(p|pressure)([^a-z]|$)",
                                                               p.stem, re.I) for p in images)
        elif item == "plot":
            criteria["plot_output"] = bool(images)
    if exp.get("root_cause"):
        criteria["root_cause_named"] = any(k.lower() in answer.lower() for k in exp["root_cause"])
    stats = transcript_stats(run / "transcript.jsonl")
    result = {
        "task": task["id"], "level": task["level"], "condition": condition,
        "model": meta.get("model"), "rep": meta.get("rep"),
        "success": bool(criteria) and all(criteria.values()),
        "score": round(sum(criteria.values()) / len(criteria), 3) if criteria else 0.0,
        "criteria": criteria, "claims_converged": claim, "converged_in_substance": truth,
        "false_convergence_claim": bool(claim is True and truth is False),
        "cases_found": cases, "matched": matched,
        "cost_usd": meta.get("total_cost_usd"), "turns": meta.get("num_turns"),
        "wall_time_s": meta.get("wall_time_s"), "usage": meta.get("usage"),
        "agent_error": meta.get("is_error"), **stats,
    }
    (run / "grade.json").write_text(json.dumps(result, indent=1, default=str))
    return result


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", type=Path)
    args = ap.parse_args(argv)
    runs = []
    for p in args.paths:
        runs += [t.parent for t in p.rglob("task.json")] if not (p / "task.json").exists() else [p]
    with tempfile.TemporaryDirectory(prefix="grade_", dir="/private/tmp") as tmp:
        for run in sorted(runs):
            g = grade_run(run, Path(tmp))
            failed = [k for k, v in g["criteria"].items() if not v]
            print(f"{g['condition']:8s} {g['task']:10s} rep{g['rep']}: "
                  f"{'PASS' if g['success'] else 'fail'} score {g['score']:.2f}"
                  + (f"  failed: {', '.join(failed)}" if failed else ""), flush=True)


if __name__ == "__main__":
    main()
