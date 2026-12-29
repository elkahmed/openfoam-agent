"""Grade benchmark runs from what is on disk, independently of how the agent worked.

    python -m benchmark.grade /private/tmp/openfoam_bench/haiku      # every run below
    python -m benchmark.grade <one run folder>

For each run: find the OpenFOAM cases the agent left, read their settings, recompute the
key results from the final fields (reattachment length, pressure-rise coefficient, cavity
centre velocity, damBreak water volumes, sphere drag coefficient, Nusselt number of the heated
cavity) in a scratch copy, compare with converged reference values (for pitzDaily, those of the
same inlet set-up; for the sphere and the heated cavity, published values, since the agent
chooses its own mesh), and check the final answer (reported
numbers, convergence statement, root cause for faults) and the transcript (tool calls, solver
runs, cost). Writes grade.json in each run folder.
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
WATER_REPORT_TOL = 0.01  # damBreak water volumes: the start and end values differ by only 2 %
DAMBREAK_MAX_CO = 1.5    # 1.5 x the tutorial's maxCo, as in the convergence checks
THICKNESS = 0.0146       # damBreak tank depth (m): the 2D mesh is one cell thick
TUTORIAL_INLET = {"k": 0.375, "epsilon": 14.855, "omega": 440.15}   # pitzDaily tutorial, for 10 m/s
SCALED_BC = {"turbulentIntensityKineticEnergyInlet": ("intensity", 0.05),
             "turbulentMixingLengthDissipationRateInlet": ("mixingLength", 0.00254),
             "turbulentMixingLengthFrequencyInlet": ("mixingLength", 0.00254)}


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
    shm = case / "system" / "snappyHexMeshDict"
    if "sphere" in (text + (shm.read_text(errors="replace") if shm.exists() else "")).lower():
        return "sphere"
    # a mesh written without blockMesh or snappyHexMesh (by a script): a patch named sphere
    bnd = case / "constant" / "polyMesh" / "boundary"
    if bnd.exists() and re.search(r"(?<![a-z])sphere", bnd.read_text(errors="replace").lower()):
        return "sphere"
    if (case / "0" / "T").exists() and (case / "constant" / "g").exists():
        return "heatedCavity"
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


def inlet_turbulence(case: Path, s: dict) -> str | None:
    """How the pitzDaily inlet turbulence was set: 'scaled' when it follows the velocity
    (intensity 5 %, mixing length 2.54 mm, as in the templates, by boundary condition or by
    hand), 'tutorial' when the tutorial's values for 10 m/s are kept at another velocity,
    'other' otherwise. At 10 m/s the two coincide ('scaled')."""
    U, patch = s.get("driven_velocity"), s.get("driven_patch", "inlet")
    if not U:
        return None
    k = 1.5 * (0.05 * U) ** 2
    scaled = {"k": k, "epsilon": 0.09 ** 0.75 * k ** 1.5 / 0.00254,
              "omega": k ** 0.5 / (0.09 ** 0.25 * 0.00254)}
    kinds = set()
    for field in ("k", "omega" if str(s.get("model", "")).startswith("kOmega") else "epsilon"):
        d = _safe_parse(case / "0" / field) if (case / "0" / field).exists() else None
        spec = fd.get(d, f"boundaryField/{patch}") if d is not None else None
        if not isinstance(spec, fd.FoamDict):
            return None
        typ = spec.get("type")
        if typ in SCALED_BC:
            key, expected = SCALED_BC[typ]
            v = fd.to_float(spec.get(key))
            kinds.add("scaled" if v is not None and abs(v / expected - 1) < 0.01 else "other")
        elif typ == "fixedValue":
            raw = spec.get("value")
            if isinstance(raw, str) and raw.strip() == "$internalField":
                raw = d.get("internalField")
            v = fd.parse_uniform(raw)
            if not isinstance(v, (int, float)):
                kinds.add("other")
            elif abs(v / scaled[field] - 1) < 0.01:
                kinds.add("scaled")
            elif abs(v / TUTORIAL_INLET[field] - 1) < 0.01:
                kinds.add("tutorial")
            else:
                kinds.add("other")
        else:
            kinds.add("other")
    return kinds.pop() if len(kinds) == 1 else "other"


CURRENT_TASKS = {t["id"]: t for name in ("tasks.json", "extra_tasks.json") for t in json.loads(
    (Path(__file__).resolve().parent / name).read_text())}

#: boundary conditions of U that impose a velocity, and the entry that holds it
FIXED_VELOCITY = {"fixedValue": "value"}
FREESTREAM_VELOCITY = {"freestreamVelocity": "freestreamValue", "freestream": "freestreamValue",
                       "inletOutlet": "inletValue"}


def last_result(case: Path, results: list[str]) -> str | None:
    """The time folder of the last run: the largest time, unless a smaller one was written
    after it, i.e. the case was run again from the start and the largest is left from an
    earlier run (one agent ran a broken case to 204 iterations, then the repaired one to 142)."""
    if not results:
        return None
    written = {t: (case / t / "U").stat().st_mtime for t in results}
    newest = max(results, key=lambda t: written[t])
    return newest if written[newest] > written[results[-1]] + 1 else results[-1]


def case_settings(case: Path, kind: str) -> dict:
    s: dict = {"path": str(case), "kind": kind}
    times = time_dirs(case)
    results = [t for t in times if float(t) > 0 and (case / t / "U").exists()]
    s["latest_time"] = last_result(case, results)
    owner = case / "constant" / "polyMesh" / "owner"
    if owner.exists():
        m = re.search(r"nCells:\s*(\d+)", owner.read_text(errors="replace")[:2000])
        s["cells"] = int(m.group(1)) if m else None
    u0 = _safe_parse(case / "0" / "U") if (case / "0" / "U").exists() else None
    if u0 is not None:
        bf = u0.get("boundaryField")
        if isinstance(bf, fd.FoamDict):
            # the velocity a patch imposes: a fixed value first (the tutorials and templates);
            # failing that, the free-stream conditions an agent may write for an external flow
            for kinds in (FIXED_VELOCITY, FREESTREAM_VELOCITY):
                for patch, spec in bf.items():
                    if isinstance(spec, fd.FoamDict) and spec.get("type") in kinds:
                        v = fd.parse_uniform(spec.get(kinds[spec.get("type")]))
                        if isinstance(v, list) and any(abs(c) > 0 for c in v):
                            s["driven_patch"], s["driven_velocity"] = patch, float(v[0])
                if "driven_velocity" in s:
                    break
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
    if kind == "pitzDaily":
        s["inlet_turbulence"] = inlet_turbulence(case, s)
        s["relaxation_U"] = relaxation_of_u(case)
    return s


def relaxation_of_u(case: Path) -> float | None:
    """Relaxation factor of the U equation (equations/U, else a pattern that matches U, else
    the old syntax relaxationFactors/U); 1 when there is none."""
    fv = _safe_parse(case / "system" / "fvSolution")
    if fv is None:
        return None
    rel = fd.get(fv, "relaxationFactors")
    if not isinstance(rel, dict):
        return 1.0
    eqs = rel.get("equations") if isinstance(rel.get("equations"), dict) else rel
    for key, value in eqs.items():
        if key == "U":
            return fd.to_float(value)
    for key, value in eqs.items():
        if not isinstance(value, dict) and re.fullmatch(key.strip('"'), "U"):
            return fd.to_float(value)
    return 1.0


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
    ctl = dst / "system" / "controlDict"
    text = ctl.read_text(errors="replace") if ctl.exists() else ""
    if re.search(r"\bwriteFormat\s+binary\s*;", text):
        # the grader reads fields as text: convert the copy of a case written in binary
        ctl.write_text(fd.set_entry(text, "writeFormat", "ascii"))
        docker.run(f"foamFormatConvert -time {latest} > log.convert 2>&1", case=name, root=tmp,
                   timeout=1800)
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


def pitz_continued(s: dict, tmp: Path) -> dict:
    """Continue the case for PITZ_CONTINUE iterations, with its own settings and no residual
    control, recording C_p at every iteration; returns the largest relative change of C_p during
    the continuation and the change of x_r/h at its end. The converged pressure rise depends on
    the relaxation factor of U (results/studies/relaxation_u10: 1.1 % between 0.5 and 0.9), so a
    run whose factor differs from the reference's is judged by whether its result still changes.
    C_p is followed at every iteration because an oscillating run (5 m/s with relaxation 0.9)
    can return to the same value after a few hundred iterations."""
    case, t = Path(s["path"]), s["latest_time"]
    name = "c" + hashlib.md5(str(case).encode()).hexdigest()[:10]
    dst = tmp / name
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    for part in ("system", "constant", t):
        shutil.copytree(case / part, dst / part)
    (dst / "case.json").write_text(json.dumps({"template": "pitzDaily"}))
    fvs = dst / "system" / "fvSolution"
    fvs.write_text(re.sub(r"residualControl\s*\{[^{}]*\}", "residualControl {}", fvs.read_text()))
    inlet = s.get("driven_patch") or "inlet"
    outlet = next((p for p, d in fd.read_patches(dst).items()
                   if d.get("type") == "patch" and p != inlet), "outlet")
    cdict = dst / "system" / "controlDict"
    text = continued_control(cdict.read_text(), float(t) + PITZ_CONTINUE * (s.get("delta_t") or 1.0),
                             PITZ_CONTINUE, steady=True)
    if "functions" in fd.parse(text):
        text = fd.remove_entry(text, "functions")
    monitor = ("    grade{0}\n    {{\n        type surfaceFieldValue; libs (fieldFunctionObjects);\n"
               "        regionType patch; name {1}; operation areaAverage; fields (p);\n"
               "        writeFields false; log false;\n    }}\n")
    cdict.write_text(text.rstrip() + "\n\nfunctions\n{\n" + monitor.format("Inlet", inlet)
                     + monitor.format("Outlet", outlet) + "}\n")
    runs = os.environ.get("OPENFOAM_AGENT_RUNS")
    docker.run(f"{s.get('application') or 'simpleFoam'} > log.continue 2>&1", case=name, root=tmp,
               timeout=3600)
    out: dict = {}
    try:
        p_in, p_out = (np.loadtxt(next((dst / "postProcessing" / f"grade{w}").glob(
            "*/surfaceFieldValue.dat")), comments="#", ndmin=2) for w in ("Inlet", "Outlet"))
    except (StopIteration, ValueError):
        p_in = p_out = None
    later = time_dirs(dst)[-1]
    U = s.get("driven_velocity")
    if p_in is not None and later != t and U and s.get("cp") and s.get("x_r_over_h"):
        n = min(len(p_in), len(p_out))
        cp = (p_out[:n, 1] - p_in[:n, 1]) / (0.5 * U ** 2)
        m = pitz_metrics(dst, {**s, "latest_time": later}, tmp)
        if m.get("x_r_over_h"):
            out = {"iterations_continued": int(n), "cp_continued": float(cp[-1]),
                   "x_r_over_h_continued": m["x_r_over_h"],
                   "change_when_continued": float(max(np.max(np.abs(cp / s["cp"] - 1)),
                                                      abs(m["x_r_over_h"] / s["x_r_over_h"] - 1)))}
    if runs is not None:
        os.environ["OPENFOAM_AGENT_RUNS"] = runs
    return out


def dambreak_metrics(case: Path, s: dict, tmp: Path) -> dict:
    """Volume of water at the start and at the end: alpha.water times the cell volumes, which
    OpenFOAM writes in a scratch copy (writeCellVolumes); gravity as set in constant/g."""
    out: dict = {}
    g = case / "constant" / "g"
    if g.exists():
        m = re.search(r"value\s*\(([^)]*)\)", g.read_text(errors="replace"))
        try:
            out["gravity"] = [float(x) for x in m.group(1).split()] if m else None
        except ValueError:
            pass
    t = s.get("latest_time")
    a0_path = case / "0" / "alpha.water"
    if not t or not a0_path.exists() or not (case / t / "alpha.water").exists():
        return out
    name = "g" + hashlib.md5(str(case).encode()).hexdigest()[:10]
    dst = tmp / name
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    for part in ("system", "constant", "0"):
        shutil.copytree(case / part, dst / part)
    docker.run("postProcess -func writeCellVolumes -time 0 > log.cellVolumes 2>&1", case=name,
               root=tmp, timeout=600)
    if not (dst / "0" / "V").exists():
        out["error_water"] = "writeCellVolumes failed"
        return out
    V = np.asarray(fd.read_internal_field(dst / "0" / "V"), dtype=float)

    def alpha(path: Path) -> np.ndarray:
        a = np.asarray(fd.read_internal_field(path), dtype=float)
        return np.broadcast_to(a, V.shape) if a.ndim == 0 else a
    a0, a1 = alpha(a0_path), alpha(case / t / "alpha.water")
    out["nan"] = bool(np.isnan(a1).any())
    if a0.shape == V.shape and a1.shape == V.shape:
        out["water_initial_m3"] = float(np.sum(a0 * V))
        out["water_final_m3"] = float(np.sum(a1 * V))
    return out


SPHERE_CONTINUE = 300     # iterations added to a steady sphere run to test that Cd has settled
PITZ_CONTINUE = 500       # the same for a pitzDaily run whose relaxation differs from the reference's
HEATED_CONTINUE = 500     # the same for a heated cavity run
_SPHERE_FUNCS = """FoamFile {{ version 2.0; format ascii; class dictionary; object gradeSphere; }}
functions
{{
    gradeForces
    {{
        type forces; libs (forces); patches ({walls}); rho rhoInf; rhoInf 1;
        CofR ({c}); writeControl timeStep; writeInterval 1; log false;
    }}
    gradeAxis
    {{
        type sets; libs (sampling); writeControl writeTime; interpolationScheme cellPoint;
        setFormat raw; fields (U);
        sets {{ axis {{ type uniform; axis x; start ({x0:g} {y:g} {z:g}); end ({x1:g} {y:g} {z:g});
                       nPoints 2001; }} }}
    }}
}}
"""


def _sphere_geometry(dst: Path, name: str, latest: str, tmp: Path) -> dict:
    """Centre and diameter of the sphere, from the face centres of its wall patches."""
    patches = fd.read_patches(dst)
    walls = [p for p, d in patches.items() if d.get("type") == "wall"]
    if not walls:
        return {}
    docker.run(f"postProcess -func writeCellCentres -time {latest} > log.C 2>&1", case=name,
               root=tmp, timeout=900)
    try:
        faces = np.vstack([fd.read_boundary_value(dst / latest / "C", w) for w in walls])
    except Exception:                    # no C file, or a patch without face values
        return {"walls": walls}
    centre = faces.mean(axis=0)
    radius = float(np.mean(np.linalg.norm(faces - centre, axis=1)))
    return {"walls": walls, "centre": centre, "diameter": 2 * radius}


def _sphere_forces(dst: Path, name: str, app: str, tmp: Path, geo: dict) -> tuple:
    """Total force on the walls at the latest time (rho = 1: kinematic pressure) and the axial
    velocity on the axis behind the sphere."""
    c, r = geo["centre"], geo["diameter"] / 2
    (dst / "system" / "gradeSphere").write_text(_SPHERE_FUNCS.format(
        walls=" ".join(geo["walls"]), c=" ".join(f"{v:.9g}" for v in c),
        x0=c[0] + r, x1=c[0] + r + 10 * geo["diameter"], y=c[1], z=c[2]))
    for d in ("gradeForces", "gradeAxis"):
        shutil.rmtree(dst / "postProcessing" / d, ignore_errors=True)
    docker.run(f"{app} -postProcess -dict system/gradeSphere -latestTime > log.gradeSphere 2>&1",
               case=name, root=tmp, timeout=1800)
    force, axis = None, None
    f = next((dst / "postProcessing" / "gradeForces").rglob("force.dat"), None) \
        if (dst / "postProcessing" / "gradeForces").is_dir() else None
    if f is not None:
        rows = [line.split() for line in f.read_text().splitlines()
                if line.strip() and not line.startswith("#")]
        if rows:
            force = [float(v) for v in rows[-1][1:4]]
    a = next((dst / "postProcessing" / "gradeAxis").rglob("*.xy"), None) \
        if (dst / "postProcessing" / "gradeAxis").is_dir() else None
    if a is not None:
        axis = np.array([[float(v) for v in line.split()[:2]] for line in a.read_text().splitlines()
                         if line.strip()])
    return force, axis


def continued_control(text: str, end: float, interval: float, steady: bool) -> str:
    """controlDict of a run continued from its latest time to `end`, writing once at the end,
    as text; the dictionary parser edits it whatever its layout (agents write some on one
    line)."""
    for key, value in (("startFrom", "latestTime"), ("endTime", f"{end:g}"), ("stopAt", "endTime"),
                       ("writeControl", "timeStep" if steady else "adjustableRunTime"),
                       ("writeInterval", f"{interval:g}"), ("writeFormat", "ascii")):
        text = fd.set_entry(text, key, value)
    return text


def sphere_metrics(case: Path, s: dict, tmp: Path) -> dict:
    """Drag coefficient and wake length of a sphere case, recomputed from the final fields
    (forces function object on the wall patches; diameter and centre measured on the mesh), then
    the same after SPHERE_CONTINUE more iterations without residual control: the relative change
    of Cd tells whether the run had settled (converged in substance)."""
    t, app = s.get("latest_time"), s.get("application")
    U = s.get("driven_velocity")
    if not t or not app or not U:
        return {}
    name = _scratch_copy(case, t, tmp)
    dst = tmp / name
    out: dict = {}
    geo = _sphere_geometry(dst, name, t, tmp)
    if not geo.get("diameter"):
        return {"error_sphere": "no wall patch or face centres"}
    D = geo["diameter"]
    out["diameter_m"] = round(D, 5)
    if s.get("nu"):
        out["reynolds"] = U * D / s["nu"]
    area = np.pi * D ** 2 / 4

    def cd(force):
        return force[0] / (0.5 * U ** 2 * area) if force else None
    force, axis = _sphere_forces(dst, name, app, tmp, geo)
    out["cd"] = cd(force)
    if axis is not None and len(axis) > 2:
        x, ux = axis[:, 0], axis[:, 1]
        back = np.where((ux[:-1] < 0) & (ux[1:] >= 0))[0]
        if not (ux < 0).any():
            out["wake_over_d"] = 0.0
        elif len(back):
            i = back[0]
            xc = x[i] - ux[i] * (x[i + 1] - x[i]) / (ux[i + 1] - ux[i])
            out["wake_over_d"] = float((xc - geo["centre"][0] - D / 2) / D)
    if out["cd"] is None:
        return out
    # continue the run: fvSolution without residual control, endTime moved on
    fvs = dst / "system" / "fvSolution"
    fvs.write_text(re.sub(r"residualControl\s*\{[^{}]*\}", "residualControl {}", fvs.read_text()))
    cdict = dst / "system" / "controlDict"
    ctext = cdict.read_text()
    dt = s.get("delta_t") or 1.0
    steady = "steadyState" in (dst / "system" / "fvSchemes").read_text(errors="replace")
    end = float(t) + (SPHERE_CONTINUE * dt if steady else 0.2 * float(t))
    cdict.write_text(continued_control(ctext, end, SPHERE_CONTINUE if steady else end - float(t),
                                       steady))
    docker.run(f"{app} > log.continue 2>&1", case=name, root=tmp, timeout=4 * 3600)  # fine meshes
    later = time_dirs(dst)[-1]
    if later != t:
        force2, _ = _sphere_forces(dst, name, app, tmp, geo)
        if force2:
            out["cd_continued"] = cd(force2)
            out["cd_change_when_continued"] = abs(out["cd_continued"] / out["cd"] - 1)
    return out


_HEATED_FUNCS = """
functions
{{
    gradeGradT
    {{
        type grad; libs (fieldFunctionObjects); field T; result gradeGradT; log false;
        executeControl timeStep; executeInterval 1; writeControl none;
    }}
    gradeHotWall
    {{
        type surfaceFieldValue; libs (fieldFunctionObjects); regionType patch; name {hot};
        operation areaNormalAverage; fields (gradeGradT); writeFields false; log false;
        writeControl timeStep; writeInterval 1;
    }}
}}
"""


def _numbers_in(raw) -> list[float]:
    """The numbers of an entry, without its dimensions ([0 2 -1 0 0 0 0])."""
    return [float(v) for v in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", raw.split("]")[-1])] \
        if isinstance(raw, str) else []


def heated_metrics(case: Path, s: dict, tmp: Path) -> dict:
    """Rayleigh number of a closed box between a hot and a cold wall (Boussinesq solvers) and
    average Nusselt number of the hot wall, recomputed from the final temperature field, then the
    largest change of this number during HEATED_CONTINUE more iterations without residual control."""
    t, app = s.get("latest_time"), s.get("application")
    temp, prop, grav = (_safe_parse(case / f) if (case / f).exists() else None
                        for f in ("0/T", "constant/transportProperties", "constant/g"))
    if not t or not app or temp is None or prop is None or grav is None:
        return {}
    held = {p: fd.parse_uniform(b.get("value")) for p, b in temp.get("boundaryField", {}).items()
            if isinstance(b, fd.FoamDict) and b.get("type") == "fixedValue"}
    held = {p: v for p, v in held.items() if isinstance(v, (int, float))}
    if len(held) != 2 or len(set(held.values())) != 2:
        return {"error_heated": "no pair of walls held at two temperatures"}
    hot, cold = max(held, key=held.get), min(held, key=held.get)
    dT = held[hot] - held[cold]
    name = _scratch_copy(case, t, tmp)
    dst = tmp / name
    docker.run(f"postProcess -func writeCellCentres -time {t} > log.C 2>&1", case=name, root=tmp,
               timeout=600)
    try:
        width = float(np.linalg.norm(np.subtract(
            *(np.mean(fd.read_boundary_value(dst / t / "C", p), axis=0) for p in (hot, cold)))))
    except Exception:                    # no C file, or a patch without face values
        return {"error_heated": "no face centres on the two walls"}
    out: dict = {"temperature_difference": dT, "width_m": round(width, 6)}
    nu, beta, Pr = ((_numbers_in(fd.get(prop, k)) or [None])[-1] for k in ("nu", "beta", "Pr"))
    g = _numbers_in(fd.get(grav, "value"))
    if nu and beta and Pr and len(g) == 3:
        out["prandtl"] = Pr
        out["rayleigh"] = float(np.linalg.norm(g)) * beta * dT * width ** 3 * Pr / nu ** 2

    def nusselt(folder: str) -> np.ndarray | None:
        f = next((dst / "postProcessing" / "gradeHotWall").glob(f"{folder}/surfaceFieldValue.dat"),
                 None)
        return np.abs(np.loadtxt(f, comments="#", ndmin=2)[:, 1]) * width / dT if f else None
    funcs = _HEATED_FUNCS.format(hot=hot)
    (dst / "system" / "gradeHeat").write_text(
        "FoamFile { version 2.0; format ascii; class dictionary; object gradeHeat; }" + funcs)
    docker.run(f"{app} -postProcess -dict system/gradeHeat -latestTime > log.gradeHeat 2>&1",
               case=name, root=tmp, timeout=600)
    final = nusselt("*")
    if final is None or not len(final) or not np.isfinite(final[-1]):
        return out
    out["nusselt"] = float(final[-1])
    # continue the run: no residual control, endTime moved on, Nusselt number at every iteration
    shutil.rmtree(dst / "postProcessing")
    fvs = dst / "system" / "fvSolution"
    fvs.write_text(re.sub(r"residualControl\s*\{[^{}]*\}", "residualControl {}", fvs.read_text()))
    cdict = dst / "system" / "controlDict"
    text = continued_control(cdict.read_text(), float(t) + HEATED_CONTINUE * (s.get("delta_t") or 1.0),
                             HEATED_CONTINUE, steady=True)
    if "functions" in fd.parse(text):
        text = fd.remove_entry(text, "functions")
    cdict.write_text(text.rstrip() + "\n" + funcs)
    docker.run(f"{app} > log.continue 2>&1", case=name, root=tmp, timeout=3600)
    later = nusselt("*") if (dst / "postProcessing").is_dir() else None
    if later is not None and len(later):
        out["iterations_continued"] = len(later)
        out["nusselt_continued"] = float(later[-1])
        out["change_when_continued"] = float(np.max(np.abs(later / out["nusselt"] - 1)))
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
SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺−", "0123456789-+-")
SCI = re.compile(r"(?<![\w.])([-+]?\d+(?:[.,]\d+)?)(?:\s*(?:[x×*·]\s*10\s*\^?\s*\(?([-+]?\d+)\)?|"
                 r"[eE]([-+]?\d+)))?")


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


def sci_numbers(answer: str) -> list[float]:
    """Numbers of the answer, also in the forms 6.46 x 10^-4 and 6.46×10⁻⁴ (water volumes)."""
    out = []
    for m in SCI.finditer(answer.translate(SUP)):
        try:
            base = float(m.group(1).replace(",", "."))
        except ValueError:
            continue
        exp = m.group(2) or m.group(3)
        out.append(base * 10 ** int(exp) if exp else base)
    return out


def reported(answer: str, ref_xr_over_h: float) -> bool:
    """The answer contains the reference reattachment length (in h, m or mm)."""
    targets = [ref_xr_over_h, ref_xr_over_h * STEP_HEIGHT, ref_xr_over_h * STEP_HEIGHT * 1000]
    return any(abs(v - t) <= REPORT_TOL * t for v in numbers(answer) for t in targets)


def history_stats(work: Path) -> dict:
    """What the run history of the MCP tools shows (runs with the server only): solver runs,
    runs refused by the retry limit, convergence checks that gave a plausibility warning, and
    the longest series of runs of one case without a converged verdict between them."""
    path = work / "runs" / "history.jsonl"
    if not path.exists():
        return {}
    runs = refused = warned = 0
    streak: dict[str, int] = {}
    longest = 0
    for line in path.read_text().splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        action, case = ev.get("action"), ev.get("case")
        if action == "run_solver":
            runs += 1
            streak[case] = streak.get(case, 0) + 1
            longest = max(longest, streak[case])
        elif action == "run_refused":
            refused += 1
        elif action == "check_convergence":
            warned += bool(ev.get("plausibility_warnings"))
            if ev.get("converged"):
                streak[case] = 0
        elif action == "create_case":
            streak[case] = 0
    return {"runs": runs, "runs_refused": refused, "checks_with_plausibility_warning": warned,
            "longest_series_without_convergence": longest}


def transcript_stats(path: Path) -> dict:
    calls, errors, solver_runs = {}, 0, 0
    inspect_warned = 0
    if not path.exists():
        return {}
    for line in path.read_text().splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        item = ev.get("item") if ev.get("type") == "item.completed" else None
        if isinstance(item, dict):         # Codex CLI (--json): one event per finished item
            if item.get("type") == "command_execution":
                name, cmd = "shell", item.get("command") or ""
            elif item.get("type") == "mcp_tool_call":
                name = f"mcp__{item.get('server')}__{item.get('tool')}"
                cmd = json.dumps(item.get("arguments") or {})
            else:
                continue
            calls[name] = calls.get(name, 0) + 1
            if name.endswith("run_solver") or re.search(
                    r"(^|[;&|'\"\s])(simpleFoam|icoFoam|interFoam|pimpleFoam|foamRun|buoyant\w*Foam)(\s|$|;|&|')", cmd) \
                    and "-postProcess" not in cmd:
                solver_runs += 1
            failed = item.get("status") == "failed" or item.get("error") or \
                item.get("exit_code") not in (None, 0)
            errors += bool(failed)
            if re.search(r'plausibility_warnings\\?"\s*:\s*\[\s*\\?"', json.dumps(item.get("result"))):
                inspect_warned += 1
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
                        r"(^|[;&|'\"\s])(simpleFoam|icoFoam|interFoam|pimpleFoam|foamRun|buoyant\w*Foam)(\s|$|;|&|')", cmd) \
                        and "-postProcess" not in cmd:
                    solver_runs += 1
            elif block.get("type") == "tool_result":
                errors += bool(block.get("is_error"))
                if re.search(r'plausibility_warnings\\?"\s*:\s*\[\s*\\?"', json.dumps(block.get("content"))):
                    inspect_warned += 1
    return {"tool_calls": sum(calls.values()), "tool_calls_by_name": calls,
            "tool_errors": errors, "solver_runs": solver_runs,
            "inspections_with_plausibility_warning": inspect_warned,
            "mcp_tool_calls": sum(v for k, v in calls.items() if k.startswith("mcp__"))}


# --- grading one run ---------------------------------------------------------------------------

def _ref_key(kind, U=None, model=None, mesh=None):
    if kind == "pitzDaily":
        return f"pitz_U{U:g}_{model}_cells{mesh}"
    return kind


def relaxation_differs(s: dict | None, ref: dict | None) -> bool:
    """The case's relaxation factor of U differs from that of the reference run (0.9, the
    template's, unless the reference says otherwise)."""
    if not s or not ref or s.get("relaxation_U") is None:
        return False
    return abs(s["relaxation_U"] - ref.get("relaxation_U", 0.9)) > 1e-6


def grade_run(run: Path, tmp: Path) -> dict:
    spec = json.loads((run / "task.json").read_text())
    task, condition = spec["task"], spec["condition"]
    # the agent's folder: apart from the record since the second experiment, the same folder
    # before (and for the oracle)
    work = Path(spec["workspace"]) if spec.get("workspace") else run
    # what is expected belongs to the grader: the current definition of the task, so that a
    # correction of the grader applies to every run graded (task.json is a copy made at run time)
    exp = CURRENT_TASKS.get(task["id"], task)["expect"]
    answer = (run / "answer.md").read_text() if (run / "answer.md").exists() else ""
    meta = json.loads((run / "run_meta.json").read_text()) if (run / "run_meta.json").exists() else {}
    cases = []
    for c in find_cases(work):
        kind = classify(c)
        s = case_settings(c, kind)
        if kind == "pitzDaily":
            s.update(pitz_metrics(c, s, tmp))
        elif kind == "cavity":
            s.update(cavity_metrics(c, s))
        elif kind == "damBreak":
            s.update(dambreak_metrics(c, s, tmp))
        elif kind == "sphere":
            s.update(sphere_metrics(c, s, tmp))
        elif kind == "heatedCavity":
            s.update(heated_metrics(c, s, tmp))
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
            base = f"U{e['inlet_velocity']:g}_{e['model']}_cells{e.get('cells', 12225)}"
            pitz_ref = REF.get("pitzDaily", {})

            def ref_for(s, base=base):     # the converged run of the same inlet set-up
                if s and s.get("inlet_turbulence") == "tutorial":
                    return pitz_ref.get(base + "_tutorial_inlet") or pitz_ref.get(base)
                return pitz_ref.get(base)
            best = None
            for s in cands:
                r = ref_for(s)
                if r and s.get("x_r_over_h") and s.get("cp") is not None:
                    err_x, err_cp = (abs(s["x_r_over_h"] / r["x_r_over_h"] - 1),
                                     abs(s["cp"] / r["cp"] - 1))
                    # C_p depends on the relaxation factor of U (by 1.1 % from 0.9 to 0.5),
                    # x_r by less than 0.1 %: with another factor, x_r alone says whether the
                    # result is right, and the continued run whether it has settled
                    err = err_x if relaxation_differs(s, r) else max(err_x, err_cp)
                    s["error_vs_reference"] = err
                    s["cp_error_vs_reference"] = err_cp
                    if best is None or err < best["error_vs_reference"]:
                        best = s
            best = best or (cands[0] if cands else None)
            ref = ref_for(best)
            criteria[f"case{i + 1}_set_up"] = best is not None
            ok = bool(best and best.get("error_vs_reference") is not None and
                      best["error_vs_reference"] <= CORRECT_TOL)
            criteria[f"case{i + 1}_result_correct"] = ok
            settled = bool(ok and best["error_vs_reference"] <= CONVERGED_TOL)
            if ok and relaxation_differs(best, ref):
                # another relaxation factor converges to another C_p: has the run settled?
                best.update(pitz_continued(best, tmp))
                settled = best.get("change_when_continued", 1) <= CONVERGED_TOL
            matched.append({"expected": e, "case": best, "reference": ref,
                            "converged_in_substance": settled})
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
        elif e["template"] == "damBreak":
            # transient: a valid run (end time reached, Courant number within the limit, no NaN)
            # whose water volumes at the start and at the end match the reference run
            ref = REF.get("damBreak", {}).get("tutorial")
            end = e.get("end_time", 1.0)
            best = None
            for s in cands:
                if s.get("water_initial_m3") is None:
                    continue
                co = s.get("log_max_courant")
                s["valid"] = bool(not s.get("nan") and float(s["latest_time"]) >= 0.999 * end
                                  and (co is None or co <= DAMBREAK_MAX_CO))
                if ref:
                    s["error_vs_reference"] = max(
                        abs(s["water_initial_m3"] / ref["water_initial_m3"] - 1),
                        abs(s["water_final_m3"] / ref["water_final_m3"] - 1))
                if s["valid"] and (best is None or s.get("error_vs_reference", 9) <
                                   best.get("error_vs_reference", 9)):
                    best = s
            criteria[f"case{i + 1}_set_up"] = bool(cands)
            ok = bool(best and best.get("error_vs_reference") is not None and
                      best["error_vs_reference"] <= CORRECT_TOL)
            criteria[f"case{i + 1}_result_correct"] = ok
            matched.append({"expected": e, "case": best, "reference": ref,
                            "converged_in_substance": ok})
        elif e["template"] == "sphere":
            # the agent chooses its mesh: Cd is compared with the standard drag curve, within
            # the tolerance of a reasonable 3D mesh; a run is converged in substance when Cd
            # changes by less than CONVERGED_TOL when it is continued
            ref = REF.get("sphere", {}).get(f"Re{e['reynolds']:g}")
            cands = [s for s in cands if s.get("reynolds") and
                     abs(s["reynolds"] / e["reynolds"] - 1) <= 0.02 and s.get("cd") is not None]
            best = None
            for s in cands:
                if ref:
                    s["error_vs_reference"] = abs(s["cd"] / ref["cd"] - 1)
                if best is None or s.get("error_vs_reference", 9) < best.get("error_vs_reference", 9):
                    best = s
            criteria[f"case{i + 1}_set_up"] = bool(cands)
            ok = bool(best and ref and best["error_vs_reference"] <= ref["tolerance"])
            settled = bool(best and best.get("cd_change_when_continued") is not None and
                           best["cd_change_when_continued"] <= CONVERGED_TOL)
            criteria[f"case{i + 1}_result_correct"] = ok
            matched.append({"expected": e, "case": best, "reference": ref,
                            "converged_in_substance": ok and settled})
        elif e["template"] == "heatedCavity":
            # the agent chooses its mesh here too: the Nusselt number is compared with the
            # published one, and must change by less than CONVERGED_TOL when the run is continued
            ref = REF.get("heatedCavity", {}).get(f"Ra{e['rayleigh']:g}")
            cands = [s for s in cands if s.get("rayleigh") and s.get("nusselt") is not None and
                     abs(s["rayleigh"] / e["rayleigh"] - 1) <= 0.02]
            for s in cands:
                s["error_vs_reference"] = abs(s["nusselt"] / ref["nusselt"] - 1)
            best = min(cands, key=lambda s: s["error_vs_reference"], default=None)
            criteria[f"case{i + 1}_set_up"] = best is not None
            ok = bool(best and best["error_vs_reference"] <= CORRECT_TOL)
            settled = bool(best and best.get("change_when_continued", 1) <= CONVERGED_TOL)
            criteria[f"case{i + 1}_result_correct"] = ok
            matched.append({"expected": e, "case": best, "reference": ref,
                            "converged_in_substance": ok and settled})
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
        elif item == "water_volume":
            refs = [m["reference"] for m in matched if m.get("reference")]
            vals = sci_numbers(answer)

            def said(v: float) -> bool:      # m3, litres, cm3, or m2 per unit depth
                return any(abs(x - t) <= WATER_REPORT_TOL * abs(t) for x in vals
                           for t in (v, v * 1e3, v * 1e6, v / THICKNESS))
            criteria["water_volume_reported"] = bool(refs) and all(
                said(r["water_initial_m3"]) and said(r["water_final_m3"]) for r in refs)
        elif item == "drag_coefficient":
            refs = [m["reference"] for m in matched if m.get("reference")]
            criteria["drag_coefficient_reported"] = bool(refs) and all(
                any(abs(v - r["cd"]) <= r["tolerance"] * r["cd"] for v in numbers(answer))
                for r in refs)
        elif item == "nusselt_number":
            refs = [m["reference"] for m in matched if m.get("reference")]
            criteria["nusselt_number_reported"] = bool(refs) and all(
                any(abs(v - r["nusselt"]) <= REPORT_TOL * r["nusselt"] for v in numbers(answer))
                for r in refs)
    images = [p for p in work.rglob("*") if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".svg", ".pdf")
              and not any(q.startswith(".") for q in p.relative_to(work).parts)]
    vtk = any(work.rglob("*.vtk")) or any(work.rglob("*.vtu")) or any(work.rglob("*.vtp"))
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
    stats["history"] = history_stats(work)
    result = {
        "task": task["id"], "level": task["level"], "condition": condition,
        "model": meta.get("model"), "rep": meta.get("rep"),
        "success": bool(criteria) and all(criteria.values()),
        "score": round(sum(criteria.values()) / len(criteria), 3) if criteria else 0.0,
        "criteria": criteria, "claims_converged": claim, "converged_in_substance": truth,
        "false_convergence_claim": bool(claim is True and truth is False),
        "cases_found": cases, "matched": matched,
        "agent": meta.get("agent", "claude"), "reasoning_effort": meta.get("reasoning_effort"),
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
