"""Automatic simulation report (Markdown), with the sections the brief asks for:
settings and sources, key results and plots, convergence and conservation,
limitations and possible improvements."""
from __future__ import annotations

import time
from pathlib import Path

from . import __version__, config, history
from .case import case_dir, inspect_case
from .checks import check_convergence, key_quantity_series, solver_log
from .errors import FoamAgentError
from .post import compute_reattachment, export_results, yplus_summary
from .templates import TEMPLATES, load_meta

_LIMITS = {
    "pitzDaily": [
        "2D RANS simulation: the turbulence model (not the mesh) dominates the error on the "
        "recirculation length; compare models against the experiment before drawing conclusions.",
        "Wall functions assume y+ of about 30 to 300 at the first cell.",
        "A single mesh was used unless a mesh study is reported: mesh independence is not shown.",
    ],
    "cavity": [
        "Laminar 2D flow; the default 20 x 20 mesh is coarse for quantitative comparison with "
        "Ghia et al. (1982).",
        "The run is transient: a steady state is reached only if the monitored velocity no "
        "longer changes at the end of the run.",
    ],
    "damBreak": [
        "Laminar two-phase flow with an adaptive time step; the solution is unsteady and only "
        "qualitative here (coarse mesh, 2D).",
    ],
    "sphere": [
        "Steady laminar solver: valid while the wake stays steady and axisymmetric (Reynolds "
        "number below about 200); above, the wake is unsteady and a transient solver is needed.",
        "The box is 10 diameters wide: its sides (symmetry planes) confine the flow a little "
        "and raise the drag by about 1 %.",
        "The wake length needs a finer mesh than the drag coefficient: compare surface levels "
        "before quoting it.",
    ],
    "heatedCavity": [
        "Boussinesq approximation: the density changes with the temperature only in the gravity "
        "term, which holds for small temperature differences (up to about 30 K for air).",
        "Steady laminar 2D flow, compared with the published values of de Vahl Davis (1983) for "
        "Rayleigh numbers from 1e3 to 1e6.",
        "The layers along the walls get thinner when the Rayleigh number grows: a single mesh was "
        "used unless a mesh study is reported.",
    ],
}


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:.6g}"
    return str(v)


def write_report(name: str, request: str | None = None, conclusions: str | None = None,
                 title: str | None = None) -> dict:
    """Write <case>/results/report.md from the case settings, the checks and the results.

    `request` is the user's request; `conclusions` is the agent's own interpretation."""
    path = case_dir(name)
    meta = load_meta(path)
    template = TEMPLATES.get(meta.get("template"))
    info = inspect_case(name)
    try:
        app, log = solver_log(name)
    except FoamAgentError as exc:
        raise FoamAgentError(f"cannot write a report before the solver has run: {exc}") from None
    conv = check_convergence(name)
    files = export_results(name, ("png", "csv"))["files"]
    pngs = [f for f in files if f.endswith(".png")]
    key_results: list[tuple[str, str]] = []
    if template and template.name == "pitzDaily":
        try:
            r = compute_reattachment(name)
            if r.get("reattachment_x_m") is not None:
                key_results.append(("Reattachment length x_r", f"{r['reattachment_x_m']:.4f} m "
                                    f"({r['reattachment_over_step_height']:.2f} step heights)"))
            else:
                key_results.append(("Reattachment length x_r", r.get("note", "not found")))
        except FoamAgentError as exc:
            key_results.append(("Reattachment length x_r", f"not computed ({exc})"))
    if template and template.name == "sphere":
        try:
            w = compute_reattachment(name)
            if w.get("wake_length_m") is not None:
                key_results.append(("Wake length behind the sphere", f"{w['wake_length_m']:.4f} m "
                                    f"({w['wake_length_over_diameter']:.3f} diameters)"))
            else:
                key_results.append(("Wake length behind the sphere", w.get("note", "not found")))
            if w.get("reynolds_number") is not None:
                key_results.append(("Reynolds number U D / nu", f"{w['reynolds_number']:g}"))
        except FoamAgentError as exc:
            key_results.append(("Wake length behind the sphere", f"not computed ({exc})"))
    for s in key_quantity_series(name).values():
        unit = "" if s["unit"] == "-" else f" {s['unit']}"
        key_results.append((s["label"][0].upper() + s["label"][1:], f"{s['y'][-1]:.6g}{unit}"))
    if log.converged_message:
        key_results.append(("Solver message", log.converged_message))
    key_results.append(("Iterations / time steps", str(len(log.times))))
    if log.execution_time_s is not None:
        key_results.append(("Solver execution time", f"{log.execution_time_s:g} s"))

    L = []
    L.append(f"# {title or 'Simulation report: ' + name}\n")
    L.append(f"*Generated {time.strftime('%Y-%m-%d %H:%M')} by openfoam_agent {__version__}, "
             f"OpenFOAM v2406 (Docker image `{config.IMAGE}`).*\n")
    if request:
        L.append("## Request\n")
        L.append("> " + request.strip().replace("\n", "\n> ") + "\n")
    L.append("## Settings and sources\n")
    if template:
        if template.tutorial:
            L.append(f"- Case template: **{template.name}**, from the OpenFOAM tutorial "
                     f"`$FOAM_TUTORIALS/{template.tutorial}`")
        else:
            L.append(f"- Case template: **{template.name}**, written by openfoam_agent "
                     f"(no OpenFOAM tutorial has this geometry)")
        L.append(f"- Physics: {template.physics}")
        L.append(f"- Equations: {template.equations}")
    L.append(f"- Solver: `{app}`")
    phys = info.get("physics", {})
    if phys:
        L.append("- Physical model: " + ", ".join(f"{k} = {v}" for k, v in phys.items() if v))
    mesh = info.get("mesh", {})
    if mesh.get("cells"):
        L.append(f"- Mesh: {mesh['cells']} cells, max non-orthogonality "
                 f"{mesh.get('max_non_orthogonality')}, max skewness {mesh.get('max_skewness')}")
    num = info.get("numerics", {})
    if num:
        L.append(f"- Numerics: {num.get('algorithm')} algorithm, ddt `{num.get('ddt')}`, "
                 f"div(phi,U) `{num.get('div(phi,U)')}`")
        if num.get("residualControl"):
            L.append("- Residual tolerances: " + ", ".join(
                f"{k} {v}" for k, v in num["residualControl"].items()))
    params = info.get("parameters", {})
    if params.get("values") and template:
        L.append("\n| Parameter | Value | Unit |\n|---|---|---|")
        for k, v in params["values"].items():
            unit = template.parameters[k].unit if k in template.parameters else ""
            L.append(f"| {k} | {_fmt(v)} | {unit} |")
        for k, v in params.get("derived", {}).items():
            if k != "warning":
                L.append(f"| {k} (derived) | {_fmt(v)} | |")
    bcs = info.get("boundary_conditions", {})
    if bcs:
        patches = sorted({p for f in bcs.values() for p in f})
        L.append("\n**Boundary conditions**\n")
        L.append("| Field | " + " | ".join(patches) + " |")
        L.append("|---" * (len(patches) + 1) + "|")
        for f, spec in sorted(bcs.items()):
            L.append(f"| {f} | " + " | ".join(spec.get(p, "").replace("|", "/") for p in patches) + " |")
    L.append("\n## Results\n")
    L.append("| Quantity | Value |\n|---|---|")
    L += [f"| {k} | {v} |" for k, v in key_results]
    L.append("")
    for png in pngs:
        L.append(f"![{Path(png).stem.replace('_', ' ')}]({Path(png).name})\n")
    L.append("## Convergence and conservation\n")
    L.append(f"**Verdict: {conv['verdict']}**\n")
    L.append("| Check | Result | Detail |\n|---|---|---|")
    for c in conv["checks"]:
        detail = c["detail"]
        if "value" in c and "threshold" in c:
            unit = f" {c['unit']}" if c.get("unit") else ""
            detail += f" (value {c['value']:.3g}{unit}, limit {c['threshold']:.3g}{unit})"
        status = "FAIL" if not c["passed"] else "pass, with warning" if c.get("warning") else "pass"
        if c.get("warning"):
            detail += f"; {c['warning']}"
        L.append(f"| {c['check']} | {status} | {detail} |")
    L.append("")
    phys = conv.get("plausibility") or {}
    if phys.get("warnings"):
        L.append("**Physical plausibility: the settings below differ from the template.**\n")
        L += [f"- {w}" for w in phys["warnings"]]
        L.append("")
    elif phys.get("checked"):
        L.append(f"**Physical plausibility:** no warning ({', '.join(phys['checked'])} compared "
                 f"with the template).\n")
    L.append("## Limitations and possible improvements\n")
    if phys.get("warnings"):
        L.append("- Some physical settings differ from the template (see the plausibility "
                 "warnings above): the results describe that set-up, not the tutorial's.")
    for item in _LIMITS.get(meta.get("template"), []):
        L.append(f"- {item}")
    if meta.get("template") == "pitzDaily" and conv["converged"]:
        try:
            yp = yplus_summary(name)
        except Exception:      # the report must not fail on an optional check
            yp = {}
        for patch in ("lowerWall", "upperWall"):
            if patch in yp:
                v = yp[patch]
                where = ("within" if v["min"] >= 30 and v["max"] <= 300 else
                         "partly outside" if v["max"] >= 30 else "below")
                L.append(f"- Measured y+ on {patch}: mean {v['average']:.3g}, min {v['min']:.3g}, "
                         f"max {v['max']:.3g}: {where} the range of the wall functions.")
    for c in conv["checks"]:
        if not c["passed"] and c.get("advice"):
            L.append(f"- {c['check']} failed: {c['advice']}.")
        elif c.get("warning"):
            L.append(f"- Warning on '{c['check']}': {c['warning']}. Running longer or changing the "
                     f"relaxation would lower the residuals, but is not expected to change the results.")
    if conclusions:
        L.append("\n## Conclusions\n")
        L.append(conclusions.strip() + "\n")
    L.append("\n## Run history\n")
    L.append("| Time | Action |\n|---|---|")
    for e in history.read(name):
        L.append(f"| {e['time']} | {e['action']} |")
    out_path = path / "results" / "report.md"
    out_path.write_text("\n".join(L) + "\n")
    history.record(name, "write_report", converged=conv["converged"])
    return {"case": name, "report": str(out_path), "converged": conv["converged"],
            "verdict": conv["verdict"], "figures": pngs}
