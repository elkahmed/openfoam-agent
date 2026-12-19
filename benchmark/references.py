"""Reference values for the grader, from the converged CFD studies (results/studies).

    python -m benchmark.references      # writes benchmark/references.json

pitzDaily: reattachment length x_r/h and pressure-rise coefficient C_p of converged runs
(residual tolerance 1e-4) for each velocity / model / mesh used by the tasks.
Cavity: velocity magnitude at the centre (average of the 4 cells around it) and the time
after which it stays within 1 % of its final value.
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

from .grade import cavity_metrics, case_settings  # noqa: E402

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


def main() -> None:
    ref: dict = {"pitzDaily": {}, "cavity": {}, "source": "results/studies (converged runs)"}
    for study in ("velocity", "relaxation", "models", "mesh"):
        for r in json.loads((STUDIES / f"{study}.json").read_text()):
            if not r.get("converged") or r.get("reattachment_over_h") is None:
                continue
            p = r["parameters"]
            key = f"U{p['inlet_velocity']:g}_{p['turbulence_model']}_cells{r['cells']}"
            ref["pitzDaily"][key] = {"x_r_over_h": r["reattachment_over_h"],
                                     "cp": r["pressure_rise_coefficient"], "case": r["case"]}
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
    out = ROOT / "benchmark" / "references.json"
    out.write_text(json.dumps(ref, indent=1))
    print(json.dumps(ref, indent=1))


if __name__ == "__main__":
    main()
