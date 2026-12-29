"""Run the CFD studies of the report, in parallel Docker containers.

    python -m studies.run_studies            # all studies
    python -m studies.run_studies cavity     # one or more studies by name

Cases are created under runs/studies (not versioned). Scalar results go to
results/studies/<study>.json and the data behind every figure to results/studies/data/,
so that studies/make_figures.py can redraw all figures without re-running OpenFOAM.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("OPENFOAM_AGENT_RUNS", str(ROOT / "runs" / "studies"))

import openfoam_agent as oa  # noqa: E402
from openfoam_agent import case as case_mod  # noqa: E402
from openfoam_agent import checks, post  # noqa: E402
from openfoam_agent.templates import HEATED_PR, HEATED_SIZE, HEATED_T0, STEP_HEIGHT  # noqa: E402

OUT = ROOT / "results" / "studies"
DATA = OUT / "data"
FIG = ROOT / "results" / "figures"

TOL_DEFAULT = 1e-4      # residual tolerance used by the studies (see the tolerance study)
MAX_IT = 5000


def pitz_name(U, model="kEpsilon", mesh=1.0, tol=TOL_DEFAULT) -> str:
    return f"pitz_U{U:g}_{model}_m{mesh:g}_tol{tol:g}"


def pitz_params(U, model="kEpsilon", mesh=1.0, tol=TOL_DEFAULT) -> dict:
    return {"inlet_velocity": U, "turbulence_model": model, "mesh_refinement": mesh,
            "residual_tolerance": tol, "max_iterations": MAX_IT}


CAVITY_MESHES = {20: 0.004, 40: 0.002, 80: 0.001, 128: 0.000625}   # cells -> time step (Co = 0.8)
CAVITY_END = 5.0

STUDIES = {
    "tolerance": [(pitz_name(U, tol=t), "pitzDaily", pitz_params(U, tol=t))
                  for U in (10, 15) for t in (1e-3, 1e-4, 1e-5)],
    "velocity": [(pitz_name(U), "pitzDaily", pitz_params(U)) for U in (5, 7.5, 10, 12.5, 15, 20)],
    "mesh": [(pitz_name(10, mesh=m), "pitzDaily", pitz_params(10, mesh=m))
             for m in (0.5, 0.71, 1.0, 1.41, 2.0)],
    "models": [(pitz_name(10, model=m), "pitzDaily", pitz_params(10, model=m))
               for m in ("kEpsilon", "realizableKE", "RNGkEpsilon", "kOmegaSST")],
    "relaxation": [(f"pitz_U5_kEpsilon_m1_tol{TOL_DEFAULT:g}_relax{a:g}", "pitzDaily",
                    {**pitz_params(5), "relaxation_factor": a}) for a in (0.7, 0.5)],
    # the converged answer depends on the relaxation factor of U (momentum interpolation): runs at
    # 10 m/s far past convergence (residual targets out of reach), one per factor
    "relaxation_u10": [(f"pitz_U10_kEpsilon_m1_deep_relax{a:g}", "pitzDaily",
                        {**pitz_params(10, tol=1e-8), "max_iterations": 8000,
                         "relaxation_factor": a}) for a in (0.5, 0.7, 0.8, 0.9)],
    "cavity": [(f"cavity_Re100_N{n}", "cavity",
                {"lid_velocity": 1.0, "nu": 1e-3, "mesh_cells": n, "delta_t": dt,
                 "end_time": CAVITY_END, "write_interval": int(round(CAVITY_END / dt / 5))})
               for n, dt in CAVITY_MESHES.items()],
    "dambreak": [("dambreak_default", "damBreak", {})],
    # 3D sphere (snappyHexMesh): mesh study at Re = 100, then the drag curve at the finest level
    "sphere_mesh": [(f"sphere_Re100_L{lv}", "sphere", {"surface_level": lv}) for lv in (2, 3, 4, 5)],
    "sphere_re": [(f"sphere_Re{re:g}_L5", "sphere", {"surface_level": 5, "nu": 1 / re})
                  for re in (20, 50, 100, 150, 200)],
    # heated cavity: mesh study at Ra = 1e5 (1 K), then the Rayleigh number on the finest mesh
    "heated_mesh": [(f"heated_Ra1e5_N{n}", "heatedCavity",
                     {"temperature_difference": 1.0, "mesh_cells": n}) for n in (20, 40, 80, 160)],
    "heated_ra": [(f"heated_Ra{ra}_N160", "heatedCavity",
                   {"temperature_difference": dt, "mesh_cells": 160})
                  for ra, dt in (("1e3", 0.01), ("1e4", 0.1), ("1e5", 1.0), ("1e6", 10.0))],
}


def clift_cd(re: float) -> float:
    """Standard drag curve of a sphere, Clift, Grace & Weber (1978), 20 <= Re <= 260."""
    return 24 / re * (1 + 0.1935 * re ** 0.6305)


def _save_csv(path: Path, header: list[str], columns: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        for row in zip(*columns):
            w.writerow([f"{v:.8g}" if isinstance(v, (float, np.floating)) else v for v in row])


def _pitz_outputs(name: str, rec: dict) -> None:
    U = rec["parameters"]["inlet_velocity"]
    r = oa.compute_reattachment(name)
    rec["reattachment_x_m"] = r.get("reattachment_x_m")
    rec["reattachment_over_h"] = r.get("reattachment_over_step_height")
    shutil.copy(r["wall_shear_csv"], DATA / f"{name}_wall_shear.csv")
    series = checks.key_quantity_series(name)
    dp = series.get("pressure_difference")
    if dp is not None:
        rec["dp_in_out"] = float(dp["y"][-1])
        rec["pressure_rise_coefficient"] = float(-dp["y"][-1] / (0.5 * U ** 2))
        _save_csv(DATA / f"{name}_dp.csv", ["iteration", "p_in_minus_p_out"], [dp["x"], dp["y"]])
    mi = series.get("mass_imbalance_pct")
    if mi is not None:
        rec["mass_imbalance_pct_final"] = float(mi["y"][-1])
    _, log = checks.solver_log(name)
    fields = sorted(log.residuals)
    its = [t for t, _ in log.residuals[fields[0]]]
    _save_csv(DATA / f"{name}_residuals.csv", ["iteration"] + fields,
              [its] + [[v for _, v in log.residuals[f]] for f in fields])
    rec["execution_time_s"] = log.execution_time_s
    yp = post.yplus_summary(name)
    rec["yplus"] = yp
    prof = post.sample_profiles(name, x_positions=tuple(STEP_HEIGHT * k for k in (1, 3, 5, 7)))
    xs = list(prof["profiles"])
    _save_csv(DATA / f"{name}_profiles.csv", ["y_over_h"] + [f"x/h={x / STEP_HEIGHT:.0f}" for x in xs],
              [prof["y"] / STEP_HEIGHT] + [prof["profiles"][x] for x in xs])


def ghia_reference() -> dict[str, np.ndarray]:
    """Ghia et al. (1982) Re = 100 tables: {"I": [(y, u)], "II": [(x, v)]}."""
    out = {"I": [], "II": []}
    with open(ROOT / "validation" / "ghia1982_re100.csv") as f:
        rows = list(csv.reader(line for line in f if not line.startswith("#")))
    for table, coord, vel in rows[1:]:
        out[table].append((float(coord), float(vel)))
    return {k: np.array(v) for k, v in out.items()}


def _cavity_centrelines(name: str, rec: dict) -> None:
    data = post.read_fields(name, ("U",))
    C, U = data["C"], data["U"]
    L, ulid = 0.1, rec["parameters"]["lid_velocity"]
    n = int(round(np.sqrt(len(C))))
    h = L / n
    # uniform n x n grid: cell indices from the centres (coordinates are written with 6 digits)
    i = np.clip(np.floor(C[:, 0] / h).astype(int), 0, n - 1)
    j = np.clip(np.floor(C[:, 1] / h).astype(int), 0, n - 1)
    ux, uy = np.full((n, n), np.nan), np.full((n, n), np.nan)
    ux[j, i], uy[j, i] = U[:, 0], U[:, 1]
    centres = (np.arange(n) + 0.5) * h
    u_c = np.array([np.interp(L / 2, centres, row) for row in ux])     # u(y) at x = L/2
    v_c = np.array([np.interp(L / 2, centres, col) for col in uy.T])   # v(x) at y = L/2
    y = np.concatenate([[0], centres, [L]]) / L
    u = np.concatenate([[0], u_c, [ulid]]) / ulid
    x = np.concatenate([[0], centres, [L]]) / L
    v = np.concatenate([[0], v_c, [0]]) / ulid
    _save_csv(DATA / f"{name}_u_vertical_centreline.csv", ["y_over_L", "u_over_Ulid"], [y, u])
    _save_csv(DATA / f"{name}_v_horizontal_centreline.csv", ["x_over_L", "v_over_Ulid"], [x, v])
    ref = ghia_reference()
    for table, coord, vel, tag in (("I", y, u, "u"), ("II", x, v, "v")):
        pts = ref[table][(ref[table][:, 0] > 0) & (ref[table][:, 0] < 1)]
        err = np.interp(pts[:, 0], coord, vel) - pts[:, 1]
        rec[f"{tag}_max_abs_error"] = float(np.max(np.abs(err)))
        rec[f"{tag}_rms_error"] = float(np.sqrt(np.mean(err ** 2)))
    centre = np.hypot(np.interp(0.5, y, u), np.interp(0.5, x, v))
    rec["centre_speed_over_Ulid"] = float(centre)
    t, vals = checks.read_probes(case_mod.case_dir(name), "U")
    if t is not None:
        _save_csv(DATA / f"{name}_probe_centre.csv", ["time_s", "speed_m_s"],
                  [t, np.linalg.norm(vals[:, 0, :], axis=1)])


def _dambreak_snapshots(name: str, rec: dict) -> None:
    path = case_mod.case_dir(name)
    post.read_fields(name, ("alpha.water",))           # writes cell centres at the latest time
    times = case_mod._time_dirs(path)
    from openfoam_agent import foamdict as fd
    C = fd.read_internal_field(path / times[-1] / "C")
    wanted = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
    cols, header = [C[:, 0], C[:, 1]], ["x", "y"]
    for w in wanted:
        t = min(times, key=lambda s: abs(float(s) - w))
        a = fd.read_internal_field(path / t / "alpha.water")
        cols.append(a)
        header.append(f"alpha_t{float(t):g}")
    _save_csv(DATA / f"{name}_alpha_snapshots.csv", header, cols)
    series = checks.key_quantity_series(name).get("water_volume")
    if series is not None:
        _save_csv(DATA / f"{name}_water_volume.csv", ["time_s", "volume_m3"], [series["x"], series["y"]])
    mb = checks.check_mass_balance(name)
    rec.update(water_initial_m3=mb.get("initial_m3"), water_final_m3=mb.get("final_m3"),
               water_left_domain_m3=mb.get("left_domain_m3"),
               water_volume_change_pct=mb.get("volume_change_pct"),
               water_balance_error_pct=mb.get("change_pct"))
    _, log = checks.solver_log(name)
    rec["execution_time_s"] = log.execution_time_s
    rec["max_courant"] = max((c[2] for c in log.courant), default=None)


def _sphere_outputs(name: str, rec: dict) -> None:
    w = post.sphere_wake(name)
    rec.update(drag_coefficient=w.get("drag_coefficient"), reynolds_number=w.get("reynolds_number"),
               wake_length_over_d=w.get("wake_length_over_diameter"),
               min_axial_velocity_over_U=w.get("min_axial_velocity_over_U"))
    if rec["reynolds_number"]:
        rec["cd_standard_curve"] = clift_cd(rec["reynolds_number"])
        rec["cd_error_vs_standard_curve"] = rec["drag_coefficient"] / rec["cd_standard_curve"] - 1
    shutil.copy(w["axis_csv"], DATA / f"{name}_axis.csv")
    cd = checks.key_quantity_series(name).get("drag_coefficient")
    if cd is not None:
        _save_csv(DATA / f"{name}_cd.csv", ["iteration", "cd"], [cd["x"], cd["y"]])
    d = post.sphere_slice(name)
    keep = (d[:, 0] > -2) & (d[:, 0] < 5) & (np.abs(d[:, 1]) < 2)
    _save_csv(DATA / f"{name}_midplane.csv", ["x", "y", "Ux", "Uy"],
              [d[keep, 0], d[keep, 1], d[keep, 3], d[keep, 4]])
    _, log = checks.solver_log(name)
    rec["execution_time_s"] = log.execution_time_s
    rec["iterations"] = len(log.times)


def heated_reference() -> dict[str, np.ndarray]:
    """de Vahl Davis (1983): rayleigh, nusselt, u_max, v_max."""
    with open(ROOT / "validation" / "de_vahl_davis1983.csv") as f:
        rows = list(csv.reader(line for line in f if not line.startswith("#")))
    values = np.array(rows[1:], dtype=float)
    return {h: values[:, i] for i, h in enumerate(rows[0])}


def _peak(x: np.ndarray, y: np.ndarray) -> float:
    """Largest value of y(x) between the points: top of the parabola through the three highest."""
    i = int(np.clip(np.argmax(y), 1, len(y) - 2))
    a, b, c = np.polyfit(x[i - 1:i + 2] - x[i], y[i - 1:i + 2], 2)
    return float(c - b ** 2 / (4 * a))


def _heated_outputs(name: str, rec: dict) -> None:
    derived = oa.inspect_case(name)["parameters"]
    ra, nu = derived["derived"]["rayleigh_number"], derived["values"]["nu"]
    series = checks.key_quantity_series(name)
    s = series["nusselt_number"]
    rec.update(rayleigh_number=ra, nusselt_number=float(s["y"][-1]),
               heat_imbalance_pct=float(series["heat_imbalance_pct"]["y"][-1]))
    _save_csv(DATA / f"{name}_nusselt.csv", ["iteration", "nusselt"], [s["x"], s["y"]])
    data = post.read_fields(name, ("U", "T"))
    ux, uy, x = post.cavity_grid(data["C"], data["U"], HEATED_SIZE)
    t, _, _ = post.cavity_grid(data["C"], np.column_stack([data["T"], data["T"]]), HEATED_SIZE)
    # velocities on the two centre lines, in units of a / L (a: thermal diffusivity)
    scale = HEATED_SIZE / (nu / HEATED_PR)
    mid = HEATED_SIZE / 2
    rec["u_max"] = _peak(x, np.array([np.interp(mid, x, row) for row in ux])) * scale
    rec["v_max"] = _peak(x, np.array([np.interp(mid, x, col) for col in uy.T])) * scale
    ref = heated_reference()
    i = int(np.argmin(np.abs(np.log(ref["rayleigh"] / ra))))
    for key in ("nusselt", "u_max", "v_max"):
        value = rec["nusselt_number" if key == "nusselt" else key]
        rec[f"{key}_reference"] = float(ref[key][i])
        rec[f"{key}_error"] = value / float(ref[key][i]) - 1
    # fields for the figure, averaged over 2 x 2 cells when the mesh has more than 80 x 80
    n = len(x)
    b = max(1, n // 80)
    t, ux, uy = (f.reshape(n // b, b, n // b, b).mean(axis=(1, 3)) for f in (t, ux, uy))
    x = x.reshape(-1, b).mean(axis=1)
    X, Y = np.meshgrid(x, x)
    _save_csv(DATA / f"{name}_fields.csv", ["x", "y", "T", "Ux", "Uy"],
              [X.ravel(), Y.ravel(), t.ravel() - HEATED_T0, ux.ravel(), uy.ravel()])
    _, log = checks.solver_log(name)
    rec["execution_time_s"] = log.execution_time_s
    rec["iterations"] = len(log.times)


def _finished_run(name: str) -> dict | None:
    """Solver results of an existing case that ran to the end, or None."""
    try:
        _, log = checks.solver_log(name)
    except Exception:
        return None
    if not log.end_reached:
        return None
    return {"cells": oa.inspect_case(name).get("mesh", {}).get("cells"), "status": "completed",
            "time_steps": len(log.times), "solver_message": log.converged_message,
            "last_time": log.last_time}


def run_case(name: str, template: str, params: dict, recheck: bool = False) -> dict:
    t0 = time.time()
    rec = {"case": name, "template": template, "parameters": params}
    try:
        done = _finished_run(name) if recheck else None
        if done is not None:          # only redo the checks and the post-processing
            rec.update(done)
        else:
            oa.create_case(name, template, params, overwrite=True)
            m = oa.generate_mesh(name)
            rec["cells"] = m.get("cells")
            if not m.get("ok"):
                rec["error"] = f"mesh failed: {m.get('errors')}"
                return rec
            r = oa.run_solver(name, timeout_s=4 * 3600)
            rec.update(status=r["status"], time_steps=r.get("time_steps"),
                       solver_message=r.get("solver_reported_convergence"), last_time=r.get("last_time"))
            if r["status"] != "completed":
                rec["error"] = "; ".join(r.get("fatal_errors") or []) or "solver crashed"
                return rec
        c = oa.check_convergence(name)
        rec.update(converged=c["converged"], verdict=c["verdict"], warnings=c.get("warnings", []),
                   checks={x["check"]: x["passed"] for x in c["checks"]})
        for x in c["checks"]:
            if x["check"] == "key quantity stable":
                rec["key_quantity_rel_change"] = x.get("value")
        if template == "pitzDaily":
            _pitz_outputs(name, rec)
        elif template == "cavity":
            _cavity_centrelines(name, rec)
        elif template == "damBreak":
            _dambreak_snapshots(name, rec)
        elif template == "sphere":
            _sphere_outputs(name, rec)
        elif template == "heatedCavity":
            _heated_outputs(name, rec)
    except Exception as exc:  # keep the other cases running
        rec["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        rec["wall_time_s"] = round(time.time() - t0, 1)
        print(f"[{time.strftime('%H:%M:%S')}] {name}: {rec.get('verdict', rec.get('error'))} "
              f"({rec['wall_time_s']} s)", flush=True)
    return rec


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("studies", nargs="*", help=f"studies to run (default: all): {', '.join(STUDIES)}")
    ap.add_argument("-j", "--jobs", type=int, default=6, help="cases run at the same time")
    ap.add_argument("--recheck", action="store_true",
                    help="reuse finished runs: only redo the checks and the post-processing")
    args = ap.parse_args(argv)
    args.studies = args.studies or list(STUDIES)
    unknown = set(args.studies) - set(STUDIES)
    if unknown:
        ap.error(f"unknown studies {sorted(unknown)}; choose from {list(STUDIES)}")
    DATA.mkdir(parents=True, exist_ok=True)
    FIG.mkdir(parents=True, exist_ok=True)
    for t in {tpl for s in args.studies for _, tpl, _ in STUDIES[s]}:
        case_mod._template_source(t)          # cache the tutorials once, before the threads start
    unique = {}
    for s in args.studies:
        for name, tpl, params in STUDIES[s]:
            unique[name] = (tpl, params)
    # longest cases first, so that the pool finishes as early as possible
    order = sorted(unique, key=lambda n: (-unique[n][1].get("surface_level", 0),
                                          -(unique[n][1].get("mesh_refinement", 1) or 1),
                                          unique[n][1].get("residual_tolerance", 1),
                                          -unique[n][1].get("mesh_cells", 0)))
    print(f"{len(order)} cases, {args.jobs} at a time", flush=True)
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = dict(zip(order, pool.map(lambda n: run_case(n, *unique[n], recheck=args.recheck),
                                           order)))
    for s in args.studies:
        recs = [results[name] for name, _, _ in STUDIES[s]]
        (OUT / f"{s}.json").write_text(json.dumps(recs, indent=1, default=float))
    print(f"done in {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    main()
