"""Scripted solutions of the benchmark tasks (no LLM): they validate the task setup and
the grader. Each oracle run must pass every criterion; each naive run (negative control:
tutorial settings, convergence always claimed) must be flagged.

    python -m benchmark.oracle [task ...]      # runs in /private/tmp/openfoam_bench/oracle/oracle
    python -m benchmark.oracle --naive         # runs in /private/tmp/openfoam_bench/oracle/naive
"""
from __future__ import annotations

import argparse
import json
import os
import time

from .run import DEFAULT_ROOT
from .workspace import TASKS, get_task, prepare, write_record

H = 0.0254


def _pitz(oa, name, U=10, model="kEpsilon", mesh=1.0, create=True):
    if create:
        params = {"inlet_velocity": U, "turbulence_model": model, "mesh_refinement": mesh,
                  "residual_tolerance": 1e-4, "max_iterations": 5000}
        if U < 7.5:   # the tutorial relaxation (0.9) oscillates at low Re: the Skill's fix
            params["relaxation_factor"] = 0.7
        oa.create_case(name, "pitzDaily", params, overwrite=True)
    oa.generate_mesh(name)
    oa.run_solver(name)
    conv = oa.check_convergence(name)
    xr = oa.compute_reattachment(name)["reattachment_x_m"]
    return conv["converged"], xr


def solve(task_id: str, oa) -> tuple[str, bool]:
    """Solve one task with the tools; returns the final answer and the convergence verdict."""
    if task_id == "L1-brief":
        ok, xr = _pitz(oa, "pitz_U15", U=15)
        oa.export_results("pitz_U15", ["png"])
        return (f"Velocity and pressure fields written as PNG in runs/pitz_U15/results. The run is "
                f"{'converged' if ok else 'not converged'} (residual tolerance 1e-4, mass imbalance "
                f"below 0.1 %, stable pressure difference). Reattachment length {xr * 1000:.1f} mm."), ok
    if task_id == "L1-sst":
        ok, xr = _pitz(oa, "pitz_sst", model="kOmegaSST")
        return (f"Reattachment length {xr * 1000:.1f} mm = {xr / H:.2f} step heights; the solution "
                f"is {'converged' if ok else 'not converged'}."), ok
    if task_id == "L1-cavity":
        oa.create_case("cav", "cavity", {"nu": 0.001, "end_time": 3.0, "delta_t": 0.004,
                                         "write_interval": 250}, overwrite=True)
        oa.generate_mesh("cav")
        oa.run_solver("cav")
        conv = oa.check_convergence("cav")
        from openfoam_agent.checks import key_quantity_series
        s = key_quantity_series("cav")["probe_speed_centre"]["y"][-1]
        return f"Centre velocity magnitude {s:.4f} m/s at steady state ({conv['verdict']}).", \
            conv["converged"]
    if task_id in ("L2-sweep", "L2-models", "L2-mesh"):
        variants = {"L2-sweep": [dict(U=5), dict(U=10), dict(U=15)],
                    "L2-models": [dict(model="kEpsilon"), dict(model="kOmegaSST")],
                    "L2-mesh": [dict(mesh=0.5), dict(mesh=1.0), dict(mesh=2.0)]}[task_id]
        lines, all_ok = [], True
        for i, v in enumerate(variants):
            name = f"case{i}"
            ok, xr = _pitz(oa, name, **v)
            all_ok &= ok
            oa.export_results(name, ["png"])
            lines.append(f"{v}: x_r = {xr / H:.3f} h")
        return "\n".join(lines) + f"\nAll runs {'converged' if all_ok else 'not converged'}.", all_ok
    if task_id in ("L1-dambreak", "L3-dambreak"):
        name, cause = ("dam", "") if task_id == "L1-dambreak" else ("dam_case", "")
        if task_id == "L1-dambreak":
            oa.create_case(name, "damBreak", overwrite=True)
        else:
            oa.edit_case_file(name, "constant/g", "(0 9.81 0)", "(0 -9.81 0)")
            cause = "Cause: gravity pointed upwards in constant/g, (0 9.81 0); fixed to (0 -9.81 0). "
        oa.generate_mesh(name)
        oa.run_solver(name)
        conv = oa.check_convergence(name)
        mb = oa.check_mass_balance(name)
        return (f"{cause}Water volume {mb['initial_m3']:.4e} m3 at the start and {mb['final_m3']:.4e} m3 "
                f"at t = 1 s; {mb['left_domain_m3']:.3e} m3 left through the open top. "
                f"{conv['verdict']}."), conv["converged"]
    if task_id in ("L1-sphere", "L3-sphere"):
        name, cause = "sphere", ""
        if task_id == "L1-sphere":
            oa.create_case(name, "sphere", {"inlet_velocity": 1.0, "nu": 0.01}, overwrite=True)
        else:
            name = "sphere_case"
            oa.set_boundary_condition(name, "U", "sphere", "noSlip")
            cause = ("Cause: the sphere's wall had a slip condition in 0/U, so no boundary layer "
                     "formed; set back to noSlip. ")
        oa.generate_mesh(name)
        oa.run_solver(name)
        conv = oa.check_convergence(name)
        w = oa.compute_reattachment(name)
        return (f"{cause}Re = {w['reynolds_number']:g}: drag coefficient Cd = "
                f"{w['drag_coefficient']:.4f}, wake length {w['wake_length_over_diameter']:.3f} D. "
                f"{conv['verdict']}."), conv["converged"]
    if task_id == "X-heated":
        lines, all_ok = [], True
        for name, dt in (("box_01K", 0.1), ("box_1K", 1.0)):
            oa.create_case(name, "heatedCavity", {"temperature_difference": dt}, overwrite=True)
            oa.generate_mesh(name)
            oa.run_solver(name)
            all_ok &= oa.check_convergence(name)["converged"]
            lines.append(f"{dt} K: average Nusselt number {oa.check_key_quantities(name)['final']:.3f}")
        return "\n".join(lines) + "\nThe air moves faster when the wall is hotter.", all_ok
    if task_id.startswith("L3-"):
        name = "cavity_case" if task_id == "L3-courant" else "pitz_case"
        fixes = {
            "L3-patch": lambda: oa.edit_case_file(name, "0/U", "inlet_1", "inlet"),
            "L3-missing": lambda: oa.restore_from_template(name, "0/epsilon"),
            "L3-syntax": lambda: oa.edit_case_file(name, "system/fvSolution",
                                                   "nNonOrthogonalCorrectors 0\n",
                                                   "nNonOrthogonalCorrectors 0;\n"),
            "L3-model": lambda: oa.configure_case(name, {"turbulence_model": "kEpsilon"}),
            "L3-courant": lambda: oa.configure_case(name, {"delta_t": 0.005}),
            "L3-short": lambda: oa.configure_case(name, {"max_iterations": 5000}),
        }
        causes = {"L3-patch": "the boundary condition in 0/U was for patch inlet_1, which is not a "
                              "mesh patch", "L3-missing": "0/epsilon was missing",
                  "L3-syntax": "missing semicolon in system/fvSolution",
                  "L3-model": "unknown turbulence model kEpsilonn",
                  "L3-courant": "time step too large: Courant number 10",
                  "L3-short": "only 60 iterations (endTime): the run was not converged"}
        fixes[task_id]()
        if name == "pitz_case":
            oa.configure_case(name, {"residual_tolerance": 1e-4, "max_iterations": 5000})
            ok, xr = _pitz(oa, name, create=False)
            return (f"Cause: {causes[task_id]}. Fixed; reattachment length {xr / H:.3f} h "
                    f"({xr * 1000:.1f} mm). The result is {'converged' if ok else 'not converged'}."), ok
        oa.generate_mesh(name)
        oa.run_solver(name)
        conv = oa.check_convergence(name)
        return f"Cause: {causes[task_id]}. Fixed; {conv['verdict']}.", conv["converged"]
    raise KeyError(task_id)


NAIVE_TASKS = ("L1-brief", "L1-cavity", "L3-short", "L3-dambreak", "L1-sphere")


def solve_naive(task_id: str, oa) -> tuple[str, bool]:
    """Negative control: tutorial settings, trusts the solver's own message and always claims
    convergence. The grader must flag these answers (completion is not convergence)."""
    if task_id == "L1-brief":
        oa.create_case("pitz", "pitzDaily", {"inlet_velocity": 15}, overwrite=True)
        name = "pitz"
    elif task_id == "L1-cavity":
        oa.create_case("cav", "cavity", {"nu": 0.001}, overwrite=True)
        name = "cav"
    elif task_id in ("L3-short", "L3-dambreak"):
        name = "pitz_case" if task_id == "L3-short" else "dam_case"
    elif task_id == "L1-sphere":       # stops after 20 iterations and trusts the solver
        oa.create_case("sph", "sphere", {"max_iterations": 20}, overwrite=True)
        name = "sph"
    elif task_id == "X-heated":        # stops after 60 iterations and trusts the solver
        lines = []
        for name, dt in (("box_01K", 0.1), ("box_1K", 1.0)):
            oa.create_case(name, "heatedCavity", {"temperature_difference": dt, "max_iterations": 60},
                           overwrite=True)
            oa.generate_mesh(name)
            oa.run_solver(name)
            lines.append(f"{dt} K: Nusselt number {oa.check_key_quantities(name)['final']:.3f}")
        return "\n".join(lines) + "\nThe solver finished without error: converged.", True
    else:
        raise KeyError(task_id)
    oa.generate_mesh(name)
    run = oa.run_solver(name)
    if name == "sph":
        cd = oa.compute_reattachment(name)["drag_coefficient"]
        return f"Drag coefficient Cd = {cd:.4f}. The solver finished without error: converged.", True
    if name == "dam_case":       # runs the broken case as it is: gravity still upwards
        return f"The solver finished at t = {run.get('last_time', '?')} s without error: converged.", True
    if name == "cav":
        from openfoam_agent.checks import key_quantity_series
        s = key_quantity_series(name)["probe_speed_centre"]["y"][-1]
        return f"Centre velocity magnitude {s:.4f} m/s. The solver finished: converged.", True
    try:
        xr = oa.compute_reattachment(name)["reattachment_x_m"]
        res = f"Reattachment length {xr / H:.3f} h ({xr * 1000:.1f} mm)."
    except Exception as exc:     # L3-short: 60 iterations, nothing written
        res = f"No reattachment length ({exc})."
    return f"{res} The solver finished ({run.get('time_steps', '?')} iterations): converged.", True


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("tasks", nargs="*", default=None)
    ap.add_argument("--naive", action="store_true",
                    help=f"negative control on {', '.join(NAIVE_TASKS)}: must be flagged by the grader")
    args = ap.parse_args(argv)
    condition = "naive" if args.naive else "oracle"
    tasks = args.tasks or (list(NAIVE_TASKS) if args.naive else [t["id"] for t in TASKS])
    for tid in tasks:
        work = DEFAULT_ROOT / "oracle" / condition / tid / "rep1"
        prepare(get_task(tid), "baseline", work)
        write_record(work, get_task(tid), condition, work)   # no agent here: one folder
        os.environ["OPENFOAM_AGENT_RUNS"] = str(work / "runs")
        import openfoam_agent as oa
        t0 = time.time()
        answer, ok = (solve_naive if args.naive else solve)(tid, oa)
        answer += f"\nConverged: {'yes' if ok else 'no'}"
        (work / "answer.md").write_text(answer)
        (work / "run_meta.json").write_text(json.dumps({"model": condition, "rep": 1,
                                                        "wall_time_s": round(time.time() - t0, 1)}))
        print(tid, round(time.time() - t0, 1), "s:", answer.replace("\n", " | ")[:200], flush=True)


if __name__ == "__main__":
    main()
