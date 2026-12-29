"""Automatic checks: a run that completes is not always a converged run.

check_convergence() combines four questions:
1. Did the solver finish without a fatal error, NaN or floating point exception?
2. Residuals: steady runs must reach the residualControl tolerances; transient
   runs must reach endTime with a Courant number below the limit.
3. Conservation: inflow = outflow (open domains), small continuity errors
   (closed domains) or constant water volume (two-phase); in the heated cavity, also heat in =
   heat out.
4. Key quantities (inlet-outlet pressure difference, probe velocity, drag coefficient, Nusselt
   number) no longer change.
It also reports the physical plausibility warnings of physics.py (gravity, inflow direction,
fluid properties, boundary condition roles): they do not change whether the run converged, but
turn CONVERGED into CONVERGED WITH WARNINGS, so that the agent says whether the setting is
intended.
"""
from __future__ import annotations

import json
import math
import re

import numpy as np

from . import config, docker, history, physics
from . import foamdict as fd
from .case import case_dir
from .errors import FoamAgentError, FoamSyntaxError
from .logs import SolverLog, parse_solver_log
from .templates import HEATED_SIZE, load_meta, wall_temperature_difference


def _application(path) -> str:
    try:
        app = fd.get(fd.parse((path / "system/controlDict").read_text()), "application")
    except (FileNotFoundError, FoamSyntaxError) as exc:
        raise FoamAgentError(f"cannot read system/controlDict: {exc}") from None
    return app


def solver_log(name: str) -> tuple[str, SolverLog]:
    path = case_dir(name)
    app = _application(path)
    logpath = path / f"log.{app}"
    if not logpath.exists():
        raise FoamAgentError(f"no solver log ({logpath.name}): call run_solver first")
    return app, parse_solver_log(logpath)


def read_dat(path) -> np.ndarray:
    """Numeric columns of a function-object .dat file (comment lines start with #)."""
    rows = []
    for line in open(path):
        if line.startswith("#") or not line.strip():
            continue
        try:
            rows.append([float(x) for x in line.split()])
        except ValueError:
            continue
    return np.array(rows)


def _monitor(path, name: str, filename: str):
    base = path / "postProcessing" / name
    if not base.is_dir():
        return None
    starts = sorted((d for d in base.iterdir() if d.is_dir()), key=lambda d: float(d.name))
    if not starts:
        return None
    f = starts[-1] / filename
    return read_dat(f) if f.exists() else None


def read_probes(path, field: str = "U"):
    """times (n), values (n, n_probes, n_components) from postProcessing/probes."""
    base = path / "postProcessing" / "probes"
    if not base.is_dir():
        return None, None
    starts = sorted((d for d in base.iterdir() if d.is_dir()), key=lambda d: float(d.name))
    f = starts[-1] / field if starts else None
    if f is None or not f.exists():
        return None, None
    times, values = [], []
    for line in open(f):
        if line.startswith("#") or not line.strip():
            continue
        t, rest = line.split(None, 1)
        vecs = re.findall(r"\(([^()]*)\)", rest)
        vals = [[float(x) for x in v.split()] for v in vecs] if vecs else [[float(x)] for x in rest.split()]
        times.append(float(t))
        values.append(vals)
    return np.array(times), np.array(values)


def _window(n: int) -> int:
    return min(n, max(config.KEY_QUANTITY_WINDOW_MIN, int(round(n * config.KEY_QUANTITY_WINDOW_FRACTION))))


def _trend(r: np.ndarray) -> str:
    w = max(5, len(r) // 10)
    if len(r) < 2 * w:
        return "too short"
    with np.errstate(divide="ignore"):
        a = np.mean(np.log10(np.maximum(r[-2 * w:-w], 1e-300)))
        b = np.mean(np.log10(np.maximum(r[-w:], 1e-300)))
    if b - a < -0.05:
        return "decreasing"
    if b - a > 0.05:
        return "increasing"
    return "flat (stagnating)"


def _tolerance(rc: fd.FoamDict | None, field: str) -> float | None:
    if rc is None:
        return None
    raw = rc.lookup(field)
    if raw is None and re.fullmatch(r"U[xyz]", field):
        raw = rc.lookup("U")
    if raw is None and field.endswith(("x", "y", "z")):
        raw = rc.lookup(field[:-1])
    return fd.to_float(raw) if isinstance(raw, str) else None


def analyze_residual(name: str) -> dict:
    """Residual history summary: final values vs tolerances, trend, Courant, continuity."""
    path = case_dir(name)
    app, log = solver_log(name)
    try:
        fvs = fd.parse((path / "system/fvSolution").read_text())
        sch = fd.parse((path / "system/fvSchemes").read_text())
        cd = fd.parse((path / "system/controlDict").read_text())
    except (FileNotFoundError, FoamSyntaxError) as exc:
        raise FoamAgentError(f"cannot read the case settings: {exc}") from None
    steady = fd.get(sch, "ddtSchemes/default") == "steadyState"
    algo = next((a for a in ("SIMPLE", "PIMPLE", "PISO") if a in fvs), None)
    rc = fd.get(fvs, f"{algo}/residualControl") if algo else None
    rc = rc if isinstance(rc, fd.FoamDict) else None
    fields = {}
    for f, series in log.residuals.items():
        r = np.array([v for _, v in series])
        tol = _tolerance(rc, f) if steady else None
        finite = r[np.isfinite(r) & (r > 0)]
        fields[f] = {
            "first": float(r[0]), "final": float(r[-1]), "tolerance": tol,
            "below_tolerance": (bool(r[-1] < tol) if tol is not None else None),
            "orders_of_magnitude_drop": round(float(np.log10(finite[0] / finite[-1])), 2)
            if len(finite) > 1 else None,
            "trend_end_of_run": _trend(r),
        }
    end_time = fd.to_float(fd.get(cd, "endTime"))
    out = {"case": name, "solver": app, "steady": steady, "algorithm": algo,
           "iterations_or_time_steps": len(log.times), "last_time": log.last_time,
           "end_time": end_time, "solver_reported_convergence": log.converged_message,
           "fields": fields, "nan_detected": log.nan_detected,
           "fatal_errors": log.fatal_errors, "bounding_warnings": log.bounding}
    if log.continuity:
        sl = [c[1] for c in log.continuity]
        out["continuity_error_sum_local"] = {"final": sl[-1], "max": max(sl)}
    if log.courant:
        out["courant"] = {"max": max(c[2] for c in log.courant), "final_max": log.courant[-1][2]}
    if steady:
        with_tol = [v["below_tolerance"] for v in fields.values() if v["tolerance"] is not None]
        out["residuals_converged"] = bool(log.converged_message) or (bool(with_tol) and all(with_tol))
        if not out["residuals_converged"]:
            trends = [v["trend_end_of_run"] for v in fields.values() if v["below_tolerance"] is False]
            drops = [v["orders_of_magnitude_drop"] or 0 for v in fields.values()]
            if any(t == "decreasing" for t in trends):
                out["advice"] = ("residuals still decrease but did not reach the tolerances before "
                                 "endTime: increase the number of iterations (max_iterations / endTime)")
            elif any(t == "increasing" for t in trends) or min(drops, default=0) < 2:
                out["advice"] = ("residuals stagnate at a high level or grow: check the boundary "
                                 "conditions, the mesh quality and the relaxation factors")
            else:
                out["advice"] = ("residuals stagnate after dropping by several orders of magnitude. "
                                 "If the key quantity is stable and mass is conserved, the tolerance is "
                                 "stricter than this mesh and these schemes allow: loosen it "
                                 "(residual_tolerance, e.g. 1e-4). If the key quantity still oscillates, "
                                 "the iterations are not settling: lower the relaxation factors (system/"
                                 "fvSolution relaxationFactors, e.g. 0.7) and run longer")
    else:
        reached = log.last_time is not None and end_time is not None and \
            log.last_time >= end_time * (1 - 1e-9)
        out["reached_end_time"] = reached
    return out


def _open_patches(path) -> list[str]:
    return [p for p, info in fd.read_patches(path).items() if info["type"] == "patch"]


def check_mass_balance(name: str) -> dict:
    """Mass conservation: inflow vs outflow at the latest time (open domains), continuity
    errors (closed domains) or the water balance (two-phase damBreak: change of the water volume
    plus the water that left through the open top)."""
    path = case_dir(name)
    template = load_meta(path).get("template")
    limit = config.MASS_IMBALANCE_MAX_PCT
    if template == "damBreak":
        data = _monitor(path, "waterVolume", "volFieldValue.dat")
        if data is None or len(data) < 2:
            raise FoamAgentError("no waterVolume monitor output: run the solver first")
        v0, v1 = data[0, 1], data[-1, 1]
        out_flux = _monitor(path, "waterOutflow", "surfaceFieldValue.dat")
        outflow = 0.0
        if out_flux is not None and len(out_flux) > 1:
            # water leaving through the open top boundary (splashes): integral of the flux
            t, q = out_flux[:, 0], out_flux[:, 1]
            outflow = float(np.sum(q[1:] * np.diff(t)))
        error = 100 * abs(v1 - v0 + outflow) / abs(v0)
        out = {"case": name, "method": "water volume balance: V(end) - V(0) + water that left "
                                       "through the open boundary = 0",
               "initial_m3": v0, "final_m3": v1, "left_domain_m3": outflow,
               "volume_change_pct": 100 * (v1 - v0) / v0, "change_pct": error,
               "limit_pct": limit, "passed": bool(error <= limit)}
        if out_flux is None:
            out["note"] = "no waterOutflow monitor: water leaving the domain counts as an error"
        history.record(name, "check_mass_balance", balance_error_pct=error, passed=out["passed"])
        return out
    patches = _open_patches(path)
    if not patches:
        _, log = solver_log(name)
        if not log.continuity:
            raise FoamAgentError("closed domain and no continuity errors in the log")
        last = {}
        for c in log.continuity:  # one line per pressure corrector: keep the last of each step
            last[c[0]] = c
        sl = np.array([c[1] for c in last.values()])
        w = _window(len(sl))
        window_max = float(sl[-w:].max())
        out = {"case": name, "method": "closed domain: continuity error (sum local) at the end of "
                                     "each time step, over the last time steps",
               "final": float(sl[-1]), "max_in_final_window": window_max, "window_time_steps": w,
               "max_whole_run": float(sl.max()), "cumulative_final": list(last.values())[-1][3],
               "limit": 1e-5, "passed": bool(window_max < 1e-5)}
        history.record(name, "check_mass_balance", continuity_error=window_max, passed=out["passed"])
        return out
    funcs = " ".join(f"flowRatePatch(name={p})" for p in patches)
    proc = docker.run(f"postProcess -latestTime -funcs '({funcs})' 2>&1", case=name, timeout=600)
    flux = {m.group(1): float(m.group(2)) for m in
            re.finditer(r"sum\(([\w.:-]+)\) of phi = (" + r"[-+]?[\d.]+(?:[eE][-+]?\d+)?|nan" + ")",
                        proc.stdout)}
    if not flux:
        raise FoamAgentError("could not compute the flow rates (has the solver written results?): "
                             + proc.stdout[-600:])
    inflow = -sum(v for v in flux.values() if v < 0)
    outflow = sum(v for v in flux.values() if v > 0)
    imbalance = 100 * abs(inflow - outflow) / inflow if inflow > 0 else float("nan")
    out = {"case": name, "method": "volumetric flow rate through open patches at the latest time",
           "flow_rates_m3s": flux, "inflow_m3s": inflow, "outflow_m3s": outflow,
           "imbalance_pct": imbalance, "limit_pct": limit,
           "passed": bool(imbalance <= limit) if math.isfinite(imbalance) else False}
    history.record(name, "check_mass_balance", imbalance_pct=imbalance, passed=out["passed"])
    return out


def _stability(series: np.ndarray) -> dict:
    n = len(series)
    w = _window(n)
    last = series[-1]
    tail = series[-w:]
    ref = abs(last) if abs(last) > 1e-30 else max(np.max(np.abs(tail)), 1e-30)
    rel = float(np.max(np.abs(tail - last)) / ref)
    return {"final": float(last), "window_points": int(w), "relative_change_in_window": rel,
            "tolerance": config.KEY_QUANTITY_REL_TOL,
            "stable": bool(rel <= config.KEY_QUANTITY_REL_TOL)}


def key_quantity_series(name: str) -> dict:
    """Time series of the monitored key quantities (for checks and plots)."""
    path = case_dir(name)
    template = load_meta(path).get("template")
    out = {}
    if template == "pitzDaily":
        pin = _monitor(path, "pressureInlet", "surfaceFieldValue.dat")
        pout = _monitor(path, "pressureOutlet", "surfaceFieldValue.dat")
        if pin is not None and pout is not None and len(pin) and len(pout):
            n = min(len(pin), len(pout))
            out["pressure_difference"] = {"x": pin[:n, 0], "y": pin[:n, 1] - pout[:n, 1],
                                    "label": "pressure difference p_in - p_out", "unit": "m2/s2"}
    elif template == "sphere":
        cf = _monitor(path, "forceCoeffs", "coefficient.dat")
        if cf is not None and len(cf) and cf.ndim == 2 and cf.shape[1] > 1:
            out["drag_coefficient"] = {"x": cf[:, 0], "y": cf[:, 1],
                                       "label": "drag coefficient Cd of the sphere", "unit": "-"}
    if template in ("pitzDaily", "sphere"):
        qin = _monitor(path, "flowRateInlet", "surfaceFieldValue.dat")
        qout = _monitor(path, "flowRateOutlet", "surfaceFieldValue.dat")
        if qin is not None and qout is not None and len(qin) and len(qout):
            n = min(len(qin), len(qout))
            out["mass_imbalance_pct"] = {"x": qin[:n, 0],
                                         "y": 100 * np.abs(qin[:n, 1] + qout[:n, 1]) / np.abs(qin[:n, 1]),
                                         "label": "mass imbalance", "unit": "%"}
    if template == "heatedCavity":
        hot = _monitor(path, "hotWallGradT", "surfaceFieldValue.dat")
        cold = _monitor(path, "coldWallGradT", "surfaceFieldValue.dat")
        dt = wall_temperature_difference(path)
        if hot is not None and cold is not None and len(hot) and len(cold) and dt:
            # mean gradient along the outward normal: positive on the wall that heats the air
            n = min(len(hot), len(cold))
            q_hot, q_cold = hot[:n, 1], cold[:n, 1]
            out["nusselt_number"] = {"x": hot[:n, 0], "y": q_hot * HEATED_SIZE / dt,
                                     "label": "average Nusselt number of the hot wall", "unit": "-"}
            with np.errstate(divide="ignore", invalid="ignore"):
                out["heat_imbalance_pct"] = {
                    "x": hot[:n, 0], "y": 100 * np.abs(q_hot + q_cold) / np.abs(q_hot),
                    "label": "difference between the heat of the hot and the cold wall", "unit": "%"}
    if template == "cavity":
        t, v = read_probes(path, "U")
        if t is not None and len(t):
            out["probe_speed_centre"] = {"x": t, "y": np.linalg.norm(v[:, 0, :], axis=1),
                                         "label": "|U| at the cavity centre", "unit": "m/s"}
    elif template == "damBreak":
        data = _monitor(path, "waterVolume", "volFieldValue.dat")
        if data is not None and len(data):
            out["water_volume"] = {"x": data[:, 0], "y": data[:, 1], "label": "volume of water",
                                   "unit": "m3"}
    return out


def check_heat_balance(name: str) -> dict:
    """Heated cavity: the heat that enters by the hot wall leaves by the cold wall (the other
    walls are insulated), at the last iteration."""
    s = key_quantity_series(name).get("heat_imbalance_pct")
    if s is None:
        raise FoamAgentError("no hotWallGradT / coldWallGradT monitor output: run the solver first")
    value, limit = float(s["y"][-1]), config.HEAT_IMBALANCE_MAX_PCT
    return {"case": name, "method": "heat that enters by the hot wall vs heat that leaves by the "
                                    "cold wall, at the last iteration",
            "imbalance_pct": value, "limit_pct": limit,
            "passed": bool(math.isfinite(value) and value <= limit)}


def check_key_quantities(name: str) -> dict:
    """Are the monitored key quantities still changing at the end of the run?"""
    path = case_dir(name)
    template = load_meta(path).get("template")
    series = key_quantity_series(name)
    if template == "damBreak":
        return {"case": name, "applicable": False,
                "reason": "the dam break is unsteady by nature: no steady quantity is expected; "
                          "the water volume conservation is checked by check_mass_balance"}
    key = {"pitzDaily": "pressure_difference", "cavity": "probe_speed_centre",
           "sphere": "drag_coefficient", "heatedCavity": "nusselt_number"}.get(template)
    if key is None:
        return {"case": name, "applicable": False, "reason": "no key quantity defined for this case"}
    if key not in series:
        return {"case": name, "applicable": True, "passed": False,
                "reason": "monitor output is missing (system/monitors or the functions entry in "
                          "controlDict was removed, or the solver has not run)"}
    s = series[key]
    stab = _stability(np.asarray(s["y"]))
    out = {"case": name, "applicable": True, "quantity": s["label"], "unit": s["unit"], **stab,
           "passed": stab["stable"]}
    if not stab["stable"]:
        _, log = solver_log(name)
        if log.converged_message:
            out["advice"] = ("the quantity is still changing although the solver stopped on its "
                             "residual tolerances (residualControl): the tolerances are too loose. "
                             "Tighten them (configure_case residual_tolerance, e.g. 1e-4) and run again")
        else:
            out["advice"] = ("the quantity is still changing at the end of the run: run longer "
                             "(max_iterations for steady cases, end_time for transient cases)")
    return out


def check_convergence(name: str) -> dict:
    """Overall verdict. Use it before reporting any result."""
    path = case_dir(name)
    checks = []

    def add(check, passed, detail, value=None, threshold=None, advice=None, unit=None):
        c = {"check": check, "passed": passed, "detail": detail}
        if value is not None:
            c["value"] = value
        if threshold is not None:
            c["threshold"] = threshold
        if unit:
            c["unit"] = unit
        if advice and not passed:
            c["advice"] = advice
        checks.append(c)

    app, log = solver_log(name)
    ok_run = log.end_reached and not log.fatal_errors and not log.floating_point_exception \
        and not log.nan_detected
    add("solver finished cleanly", ok_run,
        "End reached, no fatal error, no NaN" if ok_run else
        "; ".join(filter(None, ["End not reached" if not log.end_reached else "",
                                "fatal error" if log.fatal_errors else "",
                                "floating point exception" if log.floating_point_exception else "",
                                "NaN in residuals" if log.nan_detected else ""])),
        advice="read the end of the log and the fatal error, fix the case and run again")
    try:
        res = analyze_residual(name)
    except FoamAgentError as exc:
        res = None
        add("residuals", False, str(exc))
    if res is not None:
        if res["steady"]:
            bad = [f"{f}={v['final']:.2e} (tol {v['tolerance']:g})" for f, v in res["fields"].items()
                   if v["below_tolerance"] is False]
            add("residuals below tolerance", res["residuals_converged"],
                res["solver_reported_convergence"] or ("not converged: " + ", ".join(bad)),
                advice=res.get("advice"))
        else:
            add("reached end time", res["reached_end_time"],
                f"last time {res['last_time']} of {res['end_time']}",
                advice="the run stopped early: see the log")
            if "courant" in res:
                limit = config.COURANT_MAX
                advice = "reduce the time step (deltaT) so that the Courant number stays below 1"
                cdict = fd.parse((path / "system/controlDict").read_text())
                if fd.get(cdict, "adjustTimeStep") in ("yes", "on", "true"):
                    # the time step is adapted to the previous step's velocity: when the flow
                    # accelerates, the Courant number overshoots maxCo for a few steps
                    limit = 1.5 * (fd.to_float(fd.get(cdict, "maxCo")) or limit)
                    advice = "lower maxCo (and maxAlphaCo) in system/controlDict"
                add("Courant number", res["courant"]["max"] <= limit,
                    f"max Courant {res['courant']['max']:.3g}", res["courant"]["max"], limit,
                    advice=advice)
    try:
        mb = check_mass_balance(name)
        val = mb.get("imbalance_pct", mb.get("change_pct", mb.get("max_in_final_window")))
        # give the unit: some agents read 0.00026 % as a flow rate, or as a fraction
        add("mass conservation", mb["passed"], mb["method"], val,
            mb.get("limit_pct", mb.get("limit")), unit="%" if "limit_pct" in mb else None,
            advice="flow rates do not balance: the solution is not converged or a boundary "
                   "condition is wrong")
    except FoamAgentError as exc:
        add("mass conservation", False, str(exc))
    if load_meta(path).get("template") == "heatedCavity":
        try:
            hb = check_heat_balance(name)
            add("heat conservation", hb["passed"], hb["method"], hb["imbalance_pct"],
                hb["limit_pct"], unit="%",
                advice="the two walls do not exchange the same heat: the solution is not converged "
                       "(tighter residual_tolerance, more iterations) or the insulated walls let "
                       "heat through")
        except FoamAgentError as exc:
            add("heat conservation", False, str(exc))
    kq = check_key_quantities(name)
    if kq.get("applicable"):
        add("key quantity stable", kq["passed"],
            f"{kq.get('quantity', 'key quantity')}: relative change "
            f"{kq.get('relative_change_in_window', float('nan')):.2e} over the last "
            f"{kq.get('window_points', '?')} points" if "quantity" in kq else kq.get("reason"),
            kq.get("relative_change_in_window"), kq.get("tolerance"), advice=kq.get("advice"))
    # Residuals above the tolerance give usable results when the solution no longer changes:
    # key quantity stable, mass conserved, residuals down by orders of magnitude. Accept them
    # with a warning instead of failing (common in RANS: residual plateaus from small
    # unsteadiness, slow convergence on fine meshes).
    warnings = []
    by_name = {c["check"]: c for c in checks}
    rc = by_name.get("residuals below tolerance")
    if rc is not None and not rc["passed"] and res is not None:
        high = [(f, v) for f, v in res["fields"].items() if v["below_tolerance"] is False]
        dropped = all((v["orders_of_magnitude_drop"] or 0) >= config.RESIDUAL_PLATEAU_MIN_DROP
                      for _, v in high)
        others_ok = all(c["passed"] for c in checks if c is not rc)
        kq_ok = by_name.get("key quantity stable", {}).get("passed", False)
        if high and dropped and others_ok and kq_ok:
            rc["passed"] = True
            rc["warning"] = ("residuals above the tolerance ("
                             + ", ".join(f"{f} {v['final']:.1e} > {v['tolerance']:g}, "
                                         f"{v['trend_end_of_run'].split(' ')[0]}" for f, v in high)
                             + f") after dropping by at least {config.RESIDUAL_PLATEAU_MIN_DROP} "
                             "orders of magnitude, but the key quantity is stable and mass is "
                             "conserved: the solution no longer changes")
            warnings.append(rc["warning"])
    plausibility = physics.plausibility(path)
    warnings += plausibility["warnings"]
    converged = all(c["passed"] for c in checks)
    failed = [c["check"] for c in checks if not c["passed"]]
    if converged and warnings:
        verdict = "CONVERGED WITH WARNINGS: " + "; ".join(warnings)
    elif converged:
        verdict = "CONVERGED: all checks passed"
    else:
        verdict = "NOT CONVERGED: failed checks: " + ", ".join(failed)
        if warnings:
            verdict += ". Warnings: " + "; ".join(warnings)
    out = {"case": name, "converged": converged, "verdict": verdict, "checks": checks,
           "warnings": warnings, "plausibility": plausibility}
    (path / "results").mkdir(exist_ok=True)
    (path / "results" / "checks.json").write_text(json.dumps(out, indent=2, default=float))
    history.record(name, "check_convergence", converged=converged, failed=failed,
                   plausibility_warnings=len(plausibility["warnings"]))
    return out
