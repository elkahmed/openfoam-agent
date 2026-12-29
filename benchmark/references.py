"""Reference values for the grader, from the converged CFD studies (results/studies).

    python -m benchmark.references      # writes benchmark/references.json

pitzDaily: reattachment length x_r/h and pressure-rise coefficient C_p of converged runs
(residual tolerance 1e-4) for each velocity / model / mesh used by the tasks. The templates
keep the inlet turbulence intensity at 5 % when the velocity changes; an agent that copies the
tutorial and changes only the velocity keeps the tutorial's inlet k and epsilon (set for
10 m/s), which changes the result: the keys ending in _tutorial_inlet are converged runs of
that set-up, at the velocities of the tasks other than 10 m/s.
Cavity: velocity magnitude at the centre (average of the 4 cells around it) and the time
after which it stays within 1 % of its final value.
damBreak: volume of water at the start and at t = 1 s of the tutorial run, computed as the
grader does (alpha.water times the cell volumes).
Sphere: the agent chooses its own 3D mesh, so the reference is the standard drag curve
(Clift, Grace & Weber 1978) with a 5 % tolerance; the mesh study (results/studies/sphere_mesh)
shows that the template's meshes fall within it.
Heated cavity (benchmark/extra_tasks.json): the published Nusselt numbers of de Vahl Davis (1983),
for the same reason.

    python -m benchmark.references --only sphere     # update one entry, keep the others
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("OPENFOAM_AGENT_RUNS", str(ROOT / "runs" / "studies"))

from openfoam_agent import case as case_mod  # noqa: E402
from openfoam_agent import checks  # noqa: E402

from .grade import TUTORIAL_INLET, cavity_metrics, case_settings, dambreak_metrics, pitz_metrics  # noqa: E402

STUDIES = ROOT / "results" / "studies"


def steady_after(t: np.ndarray, v: np.ndarray, tol: float = 0.01) -> float:
    off = np.abs(v / v[-1] - 1) > tol
    return float(t[np.where(off)[0][-1] + 1]) if off.any() else float(t[0])


def cavity_reference(name: str) -> dict:
    path = case_mod.case_dir(name)
    s = case_settings(path, "cavity")
    m = cavity_metrics(path, s)
    t, vals = checks.read_probes(path, "U")
    speed = np.linalg.norm(vals[:, 0, :], axis=1)
    return {"case": name, "centre_speed": m["centre_speed"], "steady_after_s": steady_after(t, speed),
            "cells": s.get("cells")}


def pitz_tutorial_inlet(U: float) -> dict:
    """Converged pitzDaily (k-epsilon, default mesh) at velocity U with the tutorial's inlet k and
    epsilon kept as fixed values, computed with the grader's own functions. This set-up
    converges more slowly: the residual tolerance is tightened until the convergence checks
    pass (verdict CONVERGED, with or without warnings, as for the study runs)."""
    import tempfile
    import openfoam_agent as oa
    from openfoam_agent import foamdict as fd
    name = f"ref_pitz_U{U:g}_tutorial_inlet"
    for tol in (1e-4, 1e-5, 1e-6):
        oa.create_case(name, "pitzDaily", {"inlet_velocity": U, "residual_tolerance": tol,
                                           "max_iterations": 20000, "relaxation_factor": 0.7},
                       overwrite=True)
        path = case_mod.case_dir(name)
        for field in ("k", "epsilon"):
            f = path / "0" / field
            f.write_text(fd.set_dict(f.read_text(), "boundaryField/inlet", {
                "type": "fixedValue", "value": f"uniform {TUTORIAL_INLET[field]:g}"}))
        oa.generate_mesh(name)
        oa.run_solver(name)
        verdict = oa.check_convergence(name)["verdict"]
        if verdict.startswith("CONVERGED"):      # as the study runs used for the other keys
            break
    else:
        raise RuntimeError(f"{name} did not converge: {verdict}")
    s = case_settings(path, "pitzDaily")
    runs = os.environ["OPENFOAM_AGENT_RUNS"]
    with tempfile.TemporaryDirectory(prefix="ref_", dir="/private/tmp") as tmp:
        m = pitz_metrics(path, s, Path(tmp))
    os.environ["OPENFOAM_AGENT_RUNS"] = runs          # pitz_metrics points it at its scratch copy
    return {"x_r_over_h": m["x_r_over_h"], "cp": m["cp"], "case": name, "verdict": verdict,
            "residual_tolerance": tol, "iterations": s.get("log_iterations"),
            "inlet_turbulence": "tutorial", "relaxation_U": 0.7}


SPHERE_TOLERANCE = 0.05


def sphere_reference() -> dict:
    from studies.run_studies import clift_cd
    study = json.loads((STUDIES / "sphere_mesh.json").read_text())
    return {"Re100": {
        "cd": round(clift_cd(100), 4), "tolerance": SPHERE_TOLERANCE,
        "source": "standard drag curve, Clift, Grace & Weber (1978): Cd = 24/Re (1 + 0.1935 "
                  "Re^0.6305), 20 <= Re <= 260",
        "study": {r["case"]: {"cells": r.get("cells"), "cd": r.get("drag_coefficient"),
                              "converged": r.get("converged")} for r in study}}}


def heated_reference() -> dict:
    lines = [ln for ln in (ROOT / "validation" / "de_vahl_davis1983.csv").read_text().splitlines()
             if ln and not ln.startswith("#")]
    rows = [dict(zip(lines[0].split(","), ln.split(","))) for ln in lines[1:]]
    return {f"Ra{float(r['rayleigh']):g}": {
        "nusselt": float(r["nusselt"]), "source": "de Vahl Davis (1983), average Nusselt number"}
        for r in rows}


SINGLE = {"sphere": sphere_reference, "heatedCavity": heated_reference}


def main(argv=None) -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=list(SINGLE), help="recompute this entry only")
    args = ap.parse_args(argv)
    out = ROOT / "benchmark" / "references.json"
    if args.only:
        ref = json.loads(out.read_text())
        ref[args.only] = SINGLE[args.only]()
        out.write_text(json.dumps(ref, indent=1))
        print(json.dumps(ref[args.only], indent=1))
        return
    ref: dict = {"pitzDaily": {}, "cavity": {}, "source": "results/studies (converged runs)"}
    for study in ("velocity", "relaxation", "models", "mesh"):
        for r in json.loads((STUDIES / f"{study}.json").read_text()):
            if not r.get("converged") or r.get("reattachment_over_h") is None:
                continue
            p = r["parameters"]
            key = f"U{p['inlet_velocity']:g}_{p['turbulence_model']}_cells{r['cells']}"
            ref["pitzDaily"][key] = {"x_r_over_h": r["reattachment_over_h"],
                                     "cp": r["pressure_rise_coefficient"], "case": r["case"],
                                     "relaxation_U": p.get("relaxation_factor", 0.9)}
    for U in (5, 15):
        ref["pitzDaily"][f"U{U}_kEpsilon_cells12225_tutorial_inlet"] = pitz_tutorial_inlet(U)
    cav = {r["parameters"]["mesh_cells"]: r for r in json.loads((STUDIES / "cavity.json").read_text())}
    fine = cavity_reference(cav[max(cav)]["case"])
    coarse = cavity_reference(cav[min(cav)]["case"])
    ref["cavity"]["Re100"] = {**fine, "tolerance": 0.10,
                              "steady_after_s": max(fine["steady_after_s"], coarse["steady_after_s"]),
                              "note": "finest mesh; a 20 x 20 mesh is within the 10 % tolerance"}
    tut = "ref_cavity_Re10"
    import openfoam_agent as oa
    oa.create_case(tut, "cavity", overwrite=True)
    oa.generate_mesh(tut)
    oa.run_solver(tut)
    ref["cavity"]["Re10"] = {**cavity_reference(tut), "tolerance": 0.05}
    db = json.loads((STUDIES / "dambreak.json").read_text())
    db = db[0] if isinstance(db, list) else db
    path = case_mod.case_dir(db["case"])
    import tempfile
    with tempfile.TemporaryDirectory(prefix="ref_", dir="/private/tmp") as tmp:
        m = dambreak_metrics(path, case_settings(path, "damBreak"), Path(tmp))
    ref["damBreak"] = {"tutorial": {
        "case": db["case"], "end_time": 1.0, "water_initial_m3": m["water_initial_m3"],
        "water_final_m3": m["water_final_m3"], "max_courant": db.get("max_courant"),
        "water_left_domain_m3": db.get("water_left_domain_m3"),
        "note": "tutorial settings (maxCo 1); the volumes are alpha.water times the cell volumes"}}
    for key, function in SINGLE.items():
        ref[key] = function()
    out.write_text(json.dumps(ref, indent=1))
    print(json.dumps(ref, indent=1))


if __name__ == "__main__":
    main()
