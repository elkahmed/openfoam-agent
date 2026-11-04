"""Scripted pitzDaily study: the pipeline the agent will later drive.

Usage:  python run_demo.py 10 15     # inlet velocities in m/s
Writes runs/summary.json with one entry per run.
"""
import json
import sys
import time

import foam_tools as ft

velocities = [float(v) for v in sys.argv[1:]] or [10.0, 15.0]
summary = []
for u in velocities:
    case = f"pitzDaily_U{u:g}"
    t0 = time.time()
    ft.create_case(case)
    spec = ft.modify_case(case, inlet_velocity=u)
    mesh = ft.generate_mesh(case)
    if not mesh["ok"]:
        print(case, "mesh check failed:", mesh)
        continue
    run = ft.run_solver(case)
    res = ft.analyze_log(case)
    mass = ft.check_mass_balance(case)
    ft.write_cell_centres(case)
    entry = {
        "case": case, "inlet_velocity": spec["inlet_velocity"], "mesh": mesh,
        "returncode": run["returncode"],
        **{k: v for k, v in res.items() if k != "residual_history"},
        "mass_balance": mass,
        "wall_time_s": round(time.time() - t0, 1),
    }
    summary.append(entry)
    print(json.dumps(entry, indent=2))

(ft.RUNS / "summary.json").write_text(json.dumps(summary, indent=2))
