"""Figures and tables of the report, from results/studies (written by run_studies.py).

    python -m studies.make_figures

Figures go to results/figures (PNG for screens, PDF for the report); tables to
results/tables as CSV, Markdown and LaTeX. Field plots (velocity, pressure, streamlines)
need the cases in runs/studies; every other figure is drawn from the saved data.
"""
from __future__ import annotations

import csv
import json
import math
import re
import os
from pathlib import Path

import matplotlib.tri as mtri
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("OPENFOAM_AGENT_RUNS", str(ROOT / "runs" / "studies"))

from openfoam_agent import plotting as pl  # noqa: E402
from openfoam_agent.templates import STEP_HEIGHT  # noqa: E402

plt = pl.plt
STUDIES = ROOT / "results" / "studies"
DATA = STUDIES / "data"
FIG = ROOT / "results" / "figures"
TAB = ROOT / "results" / "tables"
H = STEP_HEIGHT
NU = 1e-5


# --- helpers -----------------------------------------------------------------------

def load(study: str) -> list[dict]:
    p = STUDIES / f"{study}.json"
    return json.loads(p.read_text()) if p.exists() else []


def pitz_daily_experiment() -> dict | None:
    """Measured reattachment length of the non-reacting Pitz & Daily (1983) flow, with its source."""
    p = ROOT / "validation" / "pitz_daily1983.json"
    return json.loads(p.read_text()) if p.exists() else None


def read_csv(path: Path) -> dict[str, np.ndarray]:
    with open(path) as f:
        rows = list(csv.reader(f))
    header, body = rows[0], np.array(rows[1:], dtype=float)
    return {h: body[:, i] for i, h in enumerate(header)}


def fmt(v, digits=3) -> str:
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return "-"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (int, np.integer)):
        return f"{v:,}".replace(",", " ")
    if isinstance(v, float):
        if v != 0 and (abs(v) < 1e-3 or abs(v) >= 1e5):
            return f"{v:.{digits - 1}e}"
        if abs(v) >= 10 ** digits:
            return f"{v:,.0f}".replace(",", " ")
        return f"{v:.{digits}g}"
    return str(v)


def write_table(stem: str, header: list[str], rows: list[list], caption: str,
                notes: str | None = None, wrap: dict[int, str] | None = None,
                digits: dict[int, int] | None = None) -> None:
    """One table, three formats: CSV (raw values), Markdown and LaTeX (formatted).

    In LaTeX, the columns listed in `wrap` (index: width, e.g. "7cm") wrap their text, and a
    table wider than the line or taller than the page is scaled down to fit (adjustbox package)."""
    TAB.mkdir(parents=True, exist_ok=True)
    with open(TAB / f"{stem}.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)
    digits = digits or {}
    txt = [[fmt(v, digits.get(i, 3)) for i, v in enumerate(r)] for r in rows]

    def numeric(i: int) -> bool:
        vals = [r[i] for r in rows if r[i] not in (None, "")]
        return bool(vals) and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                                  for v in vals)
    right = [i > 0 and numeric(i) for i in range(len(header))]
    def cell(s: str) -> str:   # in Markdown, a bare | cuts the cell and <name> is hidden
        return s.replace("|", r"\|").replace("<", r"\<")
    md = [f"**{caption}**", "", "| " + " | ".join(map(cell, header)) + " |",
          "|" + "|".join("---:" if r else "---" for r in right) + "|"]
    md += ["| " + " | ".join(map(cell, r)) + " |" for r in txt]
    if notes:
        md += ["", notes]
    (TAB / f"{stem}.md").write_text("\n".join(md) + "\n")

    def tex(s: str) -> str:
        rep = {"\\": r"\textbackslash{}", "%": r"\%", "_": r"\_", "&": r"\&", "#": r"\#",
               "~": r"\~{}", "{": r"\{", "}": r"\}", "$": r"\$", "^": r"\^{}"}
        return re.sub(r"[\\%_&#~{}$^]", lambda m: rep[m.group()], s)
    wrap = wrap or {}
    cols = "".join(f">{{\\raggedright\\arraybackslash}}p{{{wrap[i]}}}" if i in wrap else "r" if r else "l"
                   for i, r in enumerate(right))
    lines = [r"\begin{table}[htbp]", r"\centering", r"\small", f"\\caption{{{tex(caption)}}}",
             f"\\label{{tab:{stem}}}", r"\begin{adjustbox}{max width=\linewidth, max totalheight=0.9\textheight}",
             f"\\begin{{tabular}}{{{cols}}}", r"\toprule",
             " & ".join(tex(h) for h in header) + r" \\", r"\midrule"]
    lines += [" & ".join(tex(c) for c in r) + r" \\" for r in txt]
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{adjustbox}"]
    if notes:
        lines.append(f"\\par\\smallskip\\footnotesize {tex(notes)}")
    lines.append(r"\end{table}")
    (TAB / f"{stem}.tex").write_text("\n".join(lines) + "\n")


def label_end(ax, x, y, text, dx=4, dy=0, **kw):
    ax.annotate(text, (x, y), xytext=(dx, dy), textcoords="offset points", va="center",
                ha="left", fontsize=8, color=pl.INK2, **kw)


def gci(phi: list[float], n_cells: list[int], dim: int = 2,
        ratios: tuple[float, float] | None = None) -> dict:
    """Grid convergence index (Celik et al. 2008), meshes ordered fine -> coarse; the
    refinement ratios are (N1/N2)^(1/dim) for meshes of N cells refined everywhere in `dim`
    dimensions, or `ratios` (r21, r32) for a mesh refined only where it matters (snappyHexMesh
    halves the cells near the body at each level: r = 2, while the total count grows less).

    The convergence ratio R = (phi2 - phi1) / (phi3 - phi2) decides whether the procedure
    applies: 0 < R < 1 monotonic convergence, -1 < R < 0 oscillatory convergence,
    |R| >= 1 divergence (no extrapolation possible)."""
    (f1, f2, f3), (n1, n2, n3) = phi, n_cells
    r21, r32 = ratios or ((n1 / n2) ** (1 / dim), (n2 / n3) ** (1 / dim))
    e21, e32 = f2 - f1, f3 - f2
    out = {"r21": r21, "r32": r32, "phi1": f1, "phi2": f2, "phi3": f3,
           "spread_pct": 100 * (max(phi) - min(phi)) / abs(f1)}
    if e21 == 0 or e32 == 0:
        return {**out, "convergence": "identical values on two meshes"}
    R = e21 / e32
    out["R"] = R
    if abs(R) >= 1:
        return {**out, "convergence": "divergent"}
    s = 1.0 if R > 0 else -1.0
    ratio = e32 / e21
    p = abs(math.log(abs(ratio))) / math.log(r21)
    for _ in range(100):
        q = math.log((r21 ** p - s) / (r32 ** p - s))
        p_new = abs(math.log(abs(ratio)) + q) / math.log(r21)
        if abs(p_new - p) < 1e-10:
            break
        p = p_new
    ext = (r21 ** p * f1 - f2) / (r21 ** p - 1)
    ea = abs((f1 - f2) / f1)
    return {**out, "order": p, "extrapolated": ext, "rel_error_fine": ea,
            "gci_fine": 1.25 * ea / (r21 ** p - 1),
            "convergence": "monotonic" if R > 0 else "oscillatory"}


# --- pitzDaily -------------------------------------------------------------------------

def tolerance_study() -> None:
    recs = load("tolerance")
    if not recs:
        return
    rows = []
    for r in recs:
        p = r["parameters"]
        rows.append([p["inlet_velocity"], p["residual_tolerance"], r.get("time_steps"),
                     bool(r.get("solver_message")), r.get("dp_in_out"),
                     r.get("pressure_rise_coefficient"), r.get("key_quantity_rel_change"),
                     r.get("reattachment_over_h"), r.get("verdict", r.get("error", "")).split(":")[0],
                     r.get("execution_time_s")])
    write_table("tolerance_study",
                ["U (m/s)", "residual tol.", "iterations", "stopped by residualControl",
                 "p_in - p_out (m2/s2)", "C_p", "change of dp, last 10 %", "x_r / h", "verdict",
                 "solver time (s)"], rows,
                "Effect of the residual tolerance on pitzDaily (k-epsilon, 12 225 cells)",
                "C_p = (p_out - p_in) / (0.5 U^2). Verdict from check_convergence: residuals, "
                "mass conservation, and change of the pressure difference below 1 % over the last "
                "10 % of the iterations.")
    fig, axes = plt.subplots(2, 2, figsize=(7.2, 5.0), sharex=True,
                             gridspec_kw={"height_ratios": [1.15, 1]})
    for col, U in enumerate((10, 15)):
        runs = sorted([r for r in recs if r["parameters"]["inlet_velocity"] == U],
                      key=lambda r: -r["parameters"]["residual_tolerance"])
        longest = runs[-1]
        d = read_csv(DATA / f"{longest['case']}_dp.csv")
        cp = -d["p_in_minus_p_out"] / (0.5 * U ** 2)
        ref = cp[-1]
        ax = axes[0, col]
        ax.axhline(0, color=pl.AXIS, lw=0.8)
        ax.plot(d["iteration"], 100 * (cp / ref - 1), color=pl.SERIES[0])
        ax.set_ylim(-8, 4)
        for r, mk, off in zip(runs[:-1], ("o", "s"), ((-6, -26), (8, 10))):
            dd = read_csv(DATA / f"{r['case']}_dp.csv")
            x = dd["iteration"][-1]
            dev = 100 * (-dd["p_in_minus_p_out"][-1] / (0.5 * U ** 2) / ref - 1)
            ax.plot([x], [dev], marker=mk, color=pl.INK, ms=6, zorder=3)
            tol = r["parameters"]["residual_tolerance"]
            ax.annotate(f"tol {tol:g}: stops at {int(x)}, {dev:+.1f} %\n"
                        f"({'converged' if r.get('converged') else 'flagged NOT converged'})",
                        (x, dev), xytext=off, textcoords="offset points", fontsize=7.5,
                        color=pl.INK2, ha="left", va="center")
        ax.set_title(f"U = {U} m/s (Re$_h$ = {U * H / NU:,.0f})".replace(",", " "), loc="left")
        if col == 0:
            ax.set_ylabel("C$_p$ vs converged value (%)")
        ax = axes[1, col]
        res = read_csv(DATA / f"{longest['case']}_residuals.csv")
        for f in ("Ux", "p", "k", "epsilon"):
            if f in res:
                ax.semilogy(res["iteration"], res[f], color=pl.FIELD_COLORS[f], label=f, lw=1.2)
        for tol, va, dy in ((1e-3, "bottom", 2), (1e-4, "top", -2)):
            ax.axhline(tol, color=pl.INK2, lw=0.9, ls=(0, (6, 4)))
            ax.annotate(f"tol {tol:g}", (995, tol), xytext=(0, dy), textcoords="offset points",
                        ha="right", va=va, fontsize=7.5, color=pl.INK2)
        ax.set_xlabel("SIMPLE iteration")
        ax.set_ylim(3e-6, 2)
        if col == 0:
            ax.set_ylabel("Initial residual")
            ax.legend(ncol=4, loc="upper right", fontsize=7.5)
    axes[0, 0].set_xlim(0, 1000)
    fig.suptitle("Tutorial tolerance 1e-3: the solver stops while the pressure difference still oscillates",
                 x=0.01, ha="left", fontsize=10.5)
    fig.tight_layout()
    pl.save(fig, FIG / "tolerance_study")


def velocity_sweep() -> None:
    recs = sorted(load("velocity"), key=lambda r: r["parameters"]["inlet_velocity"])
    if not recs:
        return
    rows = []
    for r in recs:
        U = r["parameters"]["inlet_velocity"]
        rows.append([U, round(U * H / NU), r.get("time_steps"), r.get("reattachment_x_m"),
                     r.get("reattachment_over_h"), r.get("pressure_rise_coefficient"),
                     r.get("mass_imbalance_pct_final"), r.get("verdict", r.get("error", "")).split(":")[0]])
    write_table("velocity_sweep",
                ["U (m/s)", "Re_h", "iterations", "x_r (m)", "x_r / h", "C_p", "mass imbalance (%)",
                 "verdict"], rows,
                "pitzDaily inlet-velocity sweep (k-epsilon, 12 225 cells, residual tolerance 1e-4)",
                "Re_h = U h / nu with h = 25.4 mm and nu = 1e-5 m2/s. x_r: reattachment length "
                "(sign change of the wall shear stress on the lower wall).")
    ok = [r for r in recs if r.get("reattachment_over_h") is not None]
    re = np.array([r["parameters"]["inlet_velocity"] * H / NU for r in ok])
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.7))
    for ax, key, lab in ((axes[0], "reattachment_over_h", "Reattachment length x$_r$ / h"),
                         (axes[1], "pressure_rise_coefficient", "Pressure-rise coefficient C$_p$")):
        y = np.array([r[key] for r in ok])
        ax.plot(re, y, color=pl.SERIES[0], marker="o")
        ax.set_xlabel("Re$_h$ = U h / $\\nu$")
        ax.set_title(lab, loc="left")
        ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v / 1000:g}k"))
        pad = max(0.02 * abs(y.mean()), (y.max() - y.min()) * 0.6)
        ax.set_ylim(y.min() - pad, y.max() + pad)
        for xi, yi, r in zip(re, y, ok):
            ax.annotate(f"{r['parameters']['inlet_velocity']:g} m/s", (xi, yi), xytext=(0, 7),
                        textcoords="offset points", ha="center", fontsize=7, color=pl.INK2)
    fig.tight_layout()
    pl.save(fig, FIG / "velocity_sweep")


def mesh_study() -> None:
    recs = sorted(load("mesh"), key=lambda r: r["parameters"]["mesh_refinement"])
    if not recs:
        return
    rows = []
    for r in recs:
        yp = (r.get("yplus") or {}).get("lowerWall", {})
        rows.append([r["parameters"]["mesh_refinement"], r.get("cells"), r.get("time_steps"),
                     r.get("reattachment_over_h"), r.get("pressure_rise_coefficient"),
                     yp.get("average"), yp.get("max"),
                     r.get("verdict", r.get("error", "")).split(":")[0], r.get("execution_time_s")])
    ok = [r for r in recs if r.get("reattachment_over_h") is not None]
    fine3 = sorted(ok, key=lambda r: -r["cells"])[:3]
    g_x = g_c = None
    if len(fine3) == 3:
        n = [r["cells"] for r in fine3]
        g_x = gci([r["reattachment_over_h"] for r in fine3], n)
        g_c = gci([r["pressure_rise_coefficient"] for r in fine3], n)
    notes = "Mesh refinement: factor on the number of cells in each direction (same grading)."
    for g, lab in ((g_x, "x_r/h"), (g_c, "C_p")):
        if not g:
            continue
        if "order" in g:
            notes += (f" {lab}: {g['convergence']} convergence on the three finest meshes "
                      f"(Celik et al. 2008), extrapolated {g['extrapolated']:.4g}, observed order "
                      f"{g['order']:.2f}, GCI_fine {100 * g['gci_fine']:.2f} %.")
        else:
            notes += (f" {lab}: no grid convergence on the three finest meshes (R = {g.get('R', 0):.2f}, "
                      f"{g['convergence']}); spread {g['spread_pct']:.1f} % over these meshes.")
    notes += (" The first-cell y+ falls from about 30 to 5 with refinement: the wall functions "
              "change regime, so the meshes do not form an asymptotic sequence.")
    write_table("mesh_study",
                ["refinement", "cells", "iterations", "x_r / h", "C_p", "y+ lower wall (mean)",
                 "y+ lower wall (max)", "verdict", "solver time (s)"], rows,
                "Mesh study, pitzDaily at U = 10 m/s (k-epsilon, residual tolerance 1e-4)", notes)
    (STUDIES / "gci.json").write_text(json.dumps({"reattachment_over_h": g_x,
                                                  "pressure_rise_coefficient": g_c}, indent=1))
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.8))
    cells = np.array([r["cells"] for r in ok])
    for ax, key, lab, g in ((axes[0], "reattachment_over_h", "x$_r$ / h", g_x),
                            (axes[1], "pressure_rise_coefficient", "C$_p$", g_c)):
        y = np.array([r[key] for r in ok])
        ax.plot(cells, y, color=pl.SERIES[0], marker="o")
        ax.set_xscale("log")
        ax.set_xlabel("Number of cells")
        ax.set_xticks(cells, [f"{c / 1000:.0f}k" if c >= 10000 else f"{c / 1000:.1f}k" for c in cells])
        ax.xaxis.set_minor_formatter(plt.NullFormatter())
        ax.xaxis.set_minor_locator(plt.NullLocator())
        asymptotic = g and "order" in g and g["gci_fine"] < 0.1
        if asymptotic:
            lo, hi = min(y.min(), g["extrapolated"]), max(y.max(), g["extrapolated"])
            ax.set_ylim(lo - 0.3 * (hi - lo), hi + 0.6 * (hi - lo))
            pl.reference_line(ax, g["extrapolated"], f"Richardson extrapolation {g['extrapolated']:.2f}")
            ax.set_title(f"{lab}: GCI {100 * g['gci_fine']:.1f} % on the finest mesh", loc="left")
        else:
            spread = 100 * (y.max() - y.min()) / abs(y.mean())
            if spread < 2:     # nearly mesh-independent: show it on a +/- 5 % scale
                ax.set_ylim(y.mean() * 0.95, y.mean() * 1.05)
                ax.set_title(f"{lab}: varies by only {spread:.1f} % between the meshes", loc="left")
            else:
                pad = 0.15 * (y.max() - y.min())
                ax.set_ylim(y.min() - pad, y.max() + 2 * pad)
                ax.set_title(f"{lab}: changes by {spread:.0f} % (labels: mean y+)", loc="left")
            for c, v, r in zip(cells, y, ok):
                yp = (r.get("yplus") or {}).get("lowerWall", {}).get("average")
                if yp and spread >= 2:
                    ax.annotate(f"y+ {yp:.0f}", (c, v), xytext=(0, 7), textcoords="offset points",
                                ha="center", fontsize=7, color=pl.INK2)
    fig.tight_layout()
    pl.save(fig, FIG / "mesh_study")


def relaxation_study() -> None:
    base = next((r for r in load("velocity") if r["parameters"]["inlet_velocity"] == 5), None)
    recs = ([base] if base else []) + load("relaxation")
    if len(recs) < 2:
        return
    rows = []
    for r in recs:
        rows.append([r["parameters"].get("relaxation_factor", 0.9), r.get("time_steps"),
                     bool(r.get("solver_message")), r.get("key_quantity_rel_change"),
                     r.get("reattachment_over_h"), r.get("pressure_rise_coefficient"),
                     r.get("verdict", "").split(":")[0]])
    write_table("relaxation_study",
                ["relaxation factor", "iterations", "stopped by residualControl",
                 "change of dp, last 10 %", "x_r / h", "C_p", "verdict"], rows,
                "Under-relaxation at U = 5 m/s (Re_h = 12 700, k-epsilon, residual tolerance 1e-4)",
                "With the tutorial factor 0.9 the SIMPLE iterations oscillate; 0.7 settles them; with "
                "0.5 the residuals fall below the tolerance while the solution still drifts.")
    fig, ax = plt.subplots(figsize=(7.2, 2.8))
    for i, r in enumerate(recs):
        d = read_csv(DATA / f"{r['case']}_dp.csv")
        cp = -d["p_in_minus_p_out"] / 12.5
        a = r["parameters"].get("relaxation_factor", 0.9)
        ax.plot(d["iteration"], cp, color=pl.SERIES[i], lw=1.0 if a == 0.9 else 1.5,
                label=f"relaxation {a:g}: {r.get('verdict', '').split(':')[0].lower()}")
    ax.set_xlabel("SIMPLE iteration")
    ax.set_ylabel("C$_p$")
    ax.set_ylim(0.06, 0.09)
    ax.set_xlim(0, 5000)
    ax.legend(loc="lower right")
    ax.set_title("U = 5 m/s: the pressure-rise coefficient during the iterations", loc="left")
    fig.tight_layout()
    pl.save(fig, FIG / "relaxation_study")


def relaxation_u10() -> None:
    """The converged pressure rise depends on the relaxation factor of U: runs at 10 m/s far past
    convergence, compared with the reference that the grader uses (residual tolerance 1e-4)."""
    recs = load("relaxation_u10")
    ref = next((r for r in load("velocity") if r["parameters"]["inlet_velocity"] == 10), None)
    if not recs or ref is None:
        return
    rows = []
    for r in recs:
        rows.append([f"{r['parameters']['relaxation_factor']:g}", r.get("time_steps"),
                     f"{r['reattachment_over_h']:.3f}", f"{r['pressure_rise_coefficient']:.5f}",
                     f"{(r['pressure_rise_coefficient'] / ref['pressure_rise_coefficient'] - 1) * 100:+.2f}",
                     r.get("verdict", "").split(":")[0]])
    rows.append([f"0.9, tolerance {TOL_REF:g} (reference)", ref.get("time_steps"),
                 f"{ref['reattachment_over_h']:.3f}", f"{ref['pressure_rise_coefficient']:.5f}",
                 "0", ref.get("verdict", "").split(":")[0]])
    write_table("relaxation_u10",
                ["relaxation factor of U", "iterations", "x_r / h", "C_p",
                 "C_p vs reference (%)", "verdict"], rows,
                "The converged result depends on the relaxation factor (U = 10 m/s, k-epsilon, "
                "12 225 cells, 8 000 iterations)",
                "The reattachment length changes by less than 0.1 %; the pressure-rise coefficient "
                "falls by about 0.3 % for each 0.1 removed from the factor.")
    fig, ax = plt.subplots(figsize=(7.2, 2.8))
    for i, r in enumerate(recs):
        d = read_csv(DATA / f"{r['case']}_dp.csv")
        ax.plot(d["iteration"], -d["p_in_minus_p_out"] / 50.0, color=pl.SERIES[i], lw=1.2,
                label=f"relaxation {r['parameters']['relaxation_factor']:g}")
    ax.axhline(ref["pressure_rise_coefficient"], color=pl.INK2, lw=0.8, ls="--",
               label="reference of the grader")
    ax.set_xlabel("SIMPLE iteration")
    ax.set_ylabel("C$_p$")
    ax.set_ylim(0.104, 0.110)
    ax.set_xlim(0, 8000)
    ax.legend(loc="lower right", ncol=2)
    ax.set_title("U = 10 m/s: the pressure-rise coefficient during the iterations", loc="left")
    fig.tight_layout()
    pl.save(fig, FIG / "relaxation_u10")


TOL_REF = 1e-4


MODEL_LABEL = {"kEpsilon": "k-epsilon", "realizableKE": "realizable k-epsilon",
               "RNGkEpsilon": "RNG k-epsilon", "kOmegaSST": "k-omega SST"}


def turbulence_models() -> None:
    recs = load("models")
    if not recs:
        return
    exp = pitz_daily_experiment()
    xr_exp = exp["x_r_over_h"] if exp else None

    def vs_exp(r):
        x = r.get("reattachment_over_h")
        return None if x is None or xr_exp is None else round(100 * (x / xr_exp - 1), 1)
    rows = [[MODEL_LABEL.get(r["parameters"]["turbulence_model"], r["parameters"]["turbulence_model"]),
             r.get("time_steps"), r.get("reattachment_x_m"), r.get("reattachment_over_h"), vs_exp(r),
             r.get("pressure_rise_coefficient"), r.get("verdict", r.get("error", "")).split(":")[0],
             r.get("execution_time_s")] for r in recs]
    notes = None
    if exp:
        c = exp["conditions"]
        re_exp = f"{c['Re_h']:,}".replace(",", " ")
        notes = (f"Measured: x_r = {xr_exp:g} h for the non-reacting flow at U = {c['inlet_velocity_m_s']:g} m/s, "
                 f"Re_h = {re_exp} (Pitz & Daily 1983, as reported by Cannon et al. 2001); a positive "
                 f"difference means a longer recirculation than measured. The value is quoted to the "
                 f"nearest step height, so differences below about {50 / xr_exp:.0f} % are within its "
                 f"precision.")
        sweep = {r["parameters"]["inlet_velocity"]: r.get("reattachment_over_h") for r in load("velocity")}
        if sweep.get(7.5) and sweep.get(10):
            notes += (f" These runs are at Re_h = 25 400; the velocity sweep gives x_r / h = "
                      f"{sweep[7.5]:.2f} at Re_h = 19 050 and {sweep[10]:.2f} at 25 400, so the "
                      f"difference in Reynolds number does not matter at this precision.")
    write_table("turbulence_models",
                ["model", "iterations", "x_r (m)", "x_r / h", "difference from measured (%)", "C_p", "verdict",
                 "solver time (s)"],
                rows, "Turbulence models, pitzDaily at U = 10 m/s (Re_h = 25 400, 12 225 cells)", notes)
    ok = [r for r in recs if r.get("reattachment_over_h") is not None]
    # wall shear stress along the lower wall
    fig, ax = plt.subplots(figsize=(7.2, 3.0))
    ax.axhline(0, color=pl.AXIS, lw=0.8)
    for i, r in enumerate(ok):
        d = read_csv(DATA / f"{r['case']}_wall_shear.csv")
        model = r["parameters"]["turbulence_model"]
        ax.plot(d["x_m"] / H, d["tau_along_wall_m2s2"], color=pl.SERIES[i], label=MODEL_LABEL[model])
        ax.plot([r["reattachment_over_h"]], [0], marker="o", color=pl.SERIES[i], ms=6, zorder=4)
    ax.set_xlim(0, 11.5)
    pl.reference_line(ax, 0.206 / H, "contraction starts", horizontal=False)
    ax.set_xlabel("x / h (distance from the step)")
    ax.set_ylabel("Wall shear stress along the wall (m$^2$/s$^2$)")
    ax.set_title("Lower wall: positive under the recirculation; reattachment where it changes sign "
                 "(dots)", loc="left")
    ax.legend(ncol=2, loc="lower left")
    fig.tight_layout()
    pl.save(fig, FIG / "turbulence_models_wall_shear")
    # velocity profiles
    fig, axes = plt.subplots(1, 4, figsize=(7.2, 3.0), sharey=True)
    for i, r in enumerate(ok):
        d = read_csv(DATA / f"{r['case']}_profiles.csv")
        for ax, st in zip(axes, ("x/h=1", "x/h=3", "x/h=5", "x/h=7")):
            ax.plot(d[st], d["y_over_h"], color=pl.SERIES[i],
                    label=MODEL_LABEL[r["parameters"]["turbulence_model"]], lw=1.3)
    for ax, st in zip(axes, ("1", "3", "5", "7")):
        ax.axvline(0, color=pl.AXIS, lw=0.8)
        ax.set_title(f"x / h = {st}", loc="left")
        ax.set_xlabel("U$_x$ / U$_{in}$")
        ax.set_xlim(-0.4, 1.25)
    axes[0].set_ylabel("y / h")
    axes[0].set_ylim(-1, 1)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, ncol=4, loc="lower center", bbox_to_anchor=(0.5, -0.02))
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    pl.save(fig, FIG / "turbulence_models_profiles")
    # reattachment length per model
    fig, ax = plt.subplots(figsize=(5.4, 2.4))
    names = [MODEL_LABEL[r["parameters"]["turbulence_model"]] for r in ok]
    vals = [r["reattachment_over_h"] for r in ok]
    ypos = np.arange(len(ok))[::-1]
    ax.barh(ypos, vals, height=0.45, color=pl.SERIES[0])
    for y, v in zip(ypos, vals):
        where = ", on the contraction wall" if v > 0.206 / H else ""
        ax.annotate(f"{v:.2f}{where}", (v, y), xytext=(4, 0), textcoords="offset points",
                    va="center", fontsize=8, color=pl.INK)
    ax.set_yticks(ypos, names)
    ax.set_xlabel("Reattachment length x$_r$ / h")
    ax.set_xlim(0, max(vals) * 1.45)
    ax.grid(axis="y", visible=False)
    if xr_exp is not None:
        # label to the left of the line, in the space kept free above the bars
        ax.set_ylim(-0.5, len(ok) - 0.5 + 0.8)
        ax.axvline(xr_exp, color=pl.INK2, lw=1.1, ls=(0, (6, 4)), zorder=2.5)
        ax.annotate(f"measured: {xr_exp:g} h (Pitz & Daily 1983)", (xr_exp, ax.get_ylim()[1]),
                    xytext=(-4, -2), textcoords="offset points", ha="right", va="top",
                    color=pl.INK2, fontsize=8)
    ax.set_title("Reattachment length by turbulence model (U = 10 m/s)", loc="left")
    fig.tight_layout()
    pl.save(fig, FIG / "turbulence_models_reattachment")


def pitz_fields_and_residuals() -> None:
    from openfoam_agent import post
    base = next((r for r in load("velocity") if r["parameters"]["inlet_velocity"] == 10), None)
    if base is None:
        return
    try:
        post.plot_pitz_fields(base["case"], FIG)
        for stem in ("velocity_field", "pressure_field"):
            for ext in ("png", "pdf"):
                src = FIG / f"{stem}.{ext}"
                if src.exists():
                    src.replace(FIG / f"pitz_{stem}.{ext}")
    except Exception as exc:  # the case folders are not versioned
        print("pitzDaily field plots skipped:", exc)
    res = read_csv(DATA / f"{base['case']}_residuals.csv")
    fig, ax = plt.subplots(figsize=(6.4, 2.9))
    for f in ("Ux", "Uy", "p", "k", "epsilon"):
        if f in res:
            ax.semilogy(res["iteration"], res[f], color=pl.FIELD_COLORS[f], label=f)
    ax.axhline(1e-4, color=pl.INK2, lw=1.0, ls=(0, (6, 4)))
    ax.annotate("tolerance 1e-4 (p: 1e-3)", (5, 1e-4), xytext=(0, 3),
                textcoords="offset points", ha="left", va="bottom", fontsize=7.5, color=pl.INK2)
    ax.set_xlabel("SIMPLE iteration")
    ax.set_ylabel("Initial residual")
    ax.legend(ncol=5, loc="upper right")
    ax.set_title(f"Residual history, U = 10 m/s, converged in {base.get('time_steps')} iterations",
                 loc="left")
    fig.tight_layout()
    pl.save(fig, FIG / "pitz_residuals")


# --- cavity ----------------------------------------------------------------------------

def cavity() -> None:
    recs = sorted(load("cavity"), key=lambda r: r["parameters"]["mesh_cells"])
    if not recs:
        return
    rows = []
    for r in recs:
        p = r["parameters"]
        n = p["mesh_cells"]
        co = p["lid_velocity"] * p["delta_t"] / (0.1 / n)
        rows.append([f"{n} x {n}", r.get("cells"), p["delta_t"], round(co, 2), r.get("u_rms_error"),
                     r.get("u_max_abs_error"), r.get("v_rms_error"), r.get("v_max_abs_error"),
                     r.get("centre_speed_over_Ulid"),
                     r.get("verdict", r.get("error", "")).split(":")[0]])
    write_table("cavity_validation",
                ["mesh", "cells", "time step (s)", "Courant", "u: RMS error", "u: max error",
                 "v: RMS error", "v: max error", "|U| centre / U_lid", "verdict"], rows,
                "Lid-driven cavity at Re = 100 against Ghia et al. (1982)",
                "Errors are differences in velocity divided by the lid velocity, at the 15 interior "
                "points of Ghia's Tables I (u on x = L/2) and II (v on y = L/2); icoFoam, t = 5 s. "
                "Ghia's centre values give |U| / U_lid = 0.2129.")
    ref = read_csv_ref()
    colors = pl.ordinal(len(recs))
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.3))
    for i, r in enumerate(recs):
        n = r["parameters"]["mesh_cells"]
        u = read_csv(DATA / f"{r['case']}_u_vertical_centreline.csv")
        v = read_csv(DATA / f"{r['case']}_v_horizontal_centreline.csv")
        axes[0].plot(u["u_over_Ulid"], u["y_over_L"], color=colors[i], label=f"{n} x {n}", lw=1.3)
        axes[1].plot(v["x_over_L"], v["v_over_Ulid"], color=colors[i], label=f"{n} x {n}", lw=1.3)
    kw = dict(marker="o", ls="none", ms=5, mfc="none", mec=pl.INK, mew=1.0, label="Ghia et al. (1982)")
    axes[0].plot(ref["I"][:, 1], ref["I"][:, 0], **kw)
    axes[1].plot(ref["II"][:, 0], ref["II"][:, 1], **kw)
    axes[0].set_xlabel("u / U$_{lid}$")
    axes[0].set_ylabel("y / L")
    axes[0].set_title("u on the vertical centreline", loc="left")
    axes[1].set_xlabel("x / L")
    axes[1].set_ylabel("v / U$_{lid}$")
    axes[1].set_title("v on the horizontal centreline", loc="left")
    axes[1].legend(loc="lower left", fontsize=7.5)
    fig.tight_layout()
    pl.save(fig, FIG / "cavity_ghia")
    fine = recs[-1]
    d = read_csv(DATA / f"{fine['case']}_probe_centre.csv")
    fig, ax = plt.subplots(figsize=(6.4, 2.4))
    ax.plot(d["time_s"], d["speed_m_s"], color=pl.SERIES[0])
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("|U| (m/s)")
    ax.set_title(f"Velocity at the cavity centre ({fine['parameters']['mesh_cells']}"
                 f" x {fine['parameters']['mesh_cells']}): steady after about 1 s", loc="left")
    fig.tight_layout()
    pl.save(fig, FIG / "cavity_probe")
    try:
        from openfoam_agent import post
        post.plot_cavity(fine["case"], FIG)
        for ext in ("png", "pdf"):
            (FIG / f"velocity_field.{ext}").replace(FIG / f"cavity_velocity_field.{ext}")
    except Exception as exc:
        print("cavity field plot skipped:", exc)


def read_csv_ref() -> dict[str, np.ndarray]:
    out = {"I": [], "II": []}
    with open(ROOT / "validation" / "ghia1982_re100.csv") as f:
        rows = [r for r in csv.reader(line for line in f if not line.startswith("#"))][1:]
    for t, c, v in rows:
        out[t].append((float(c), float(v)))
    return {k: np.array(v) for k, v in out.items()}


# --- damBreak --------------------------------------------------------------------------

def dambreak() -> None:
    recs = load("dambreak")
    if not recs or recs[0].get("error"):
        return
    r = recs[0]
    d = read_csv(DATA / f"{r['case']}_alpha_snapshots.csv")
    keys = [k for k in d if k.startswith("alpha_t")]
    tri = mtri.Triangulation(d["x"], d["y"])
    xc, yc = d["x"][tri.triangles].mean(axis=1), d["y"][tri.triangles].mean(axis=1)
    tri.set_mask((xc > 0.2920) & (xc < 0.3160) & (yc < 0.048))
    fig, axes = plt.subplots(2, 3, figsize=(7.2, 4.7))
    for ax, k in zip(axes.flat, keys):
        ax.grid(False)
        m = ax.tricontourf(tri, np.clip(d[k], 0, 1), levels=pl.fraction_levels(11), cmap=pl.SEQUENTIAL)
        ax.add_patch(plt.Rectangle((0.2920, 0), 0.024, 0.048, color=pl.INK2))
        ax.set_aspect("equal")
        ax.set_title(f"t = {k[7:]} s", loc="left")
        ax.set_xticks([])
        ax.set_yticks([])
        for s in ax.spines.values():
            s.set_visible(False)
    cb = fig.colorbar(m, ax=axes, shrink=0.6, pad=0.02, ticks=[0, 0.5, 1])
    cb.set_label("water volume fraction alpha", color=pl.INK2)
    cb.outline.set_visible(False)
    fig.suptitle("damBreak (interFoam, VOF): water column collapsing onto an obstacle",
                 x=0.01, ha="left", fontsize=10.5)
    pl.save(fig, FIG / "dambreak_snapshots")
    v0 = r.get("water_initial_m3") or float("nan")
    write_table("dambreak", ["quantity", "value"],
                [["cells", r.get("cells")], ["time steps (adaptive)", r.get("time_steps")],
                 ["end time (s)", r.get("last_time")],
                 ["maximum Courant number (maxCo = 1)", r.get("max_courant")],
                 ["water volume at t = 0 (m3, domain 14.6 mm thick)", v0],
                 ["water volume change in the domain (%)", r.get("water_volume_change_pct")],
                 ["water that left through the open top (% of the initial volume)",
                  100 * (r.get("water_left_domain_m3") or float("nan")) / v0],
                 ["water balance error (%)", r.get("water_balance_error_pct")],
                 ["verdict", r.get("verdict", "").split(":")[0]],
                 ["solver time (s)", r.get("execution_time_s")]],
                "damBreak demonstration run (tutorial settings)",
                "Balance: change of the water volume in the domain plus the water that left through "
                "the open top boundary, relative to the initial volume.")


# --- sphere (3D, snappyHexMesh) -----------------------------------------------------------

def clift_cd(re):
    """Standard drag curve, Clift, Grace & Weber (1978), 20 <= Re <= 260."""
    return 24 / re * (1 + 0.1935 * re ** 0.6305)


def sphere() -> None:
    mesh = sorted(load("sphere_mesh"), key=lambda r: r["parameters"]["surface_level"])
    sweep = sorted(load("sphere_re"), key=lambda r: r.get("reynolds_number") or 0)
    if not mesh:
        return
    rows = [[r["parameters"]["surface_level"], r.get("cells"),
             1 / 2 ** (r["parameters"]["surface_level"] + 1), r.get("iterations"),
             r.get("drag_coefficient"), 100 * (r.get("cd_error_vs_standard_curve") or float("nan")),
             r.get("wake_length_over_d"), r.get("verdict", r.get("error", "")).split(":")[0],
             r.get("execution_time_s")] for r in mesh]
    ok = [r for r in mesh if r.get("drag_coefficient") is not None]
    fine3 = sorted(ok, key=lambda r: -r["cells"])[:3]
    notes = (f"Re = 100; standard drag curve (Clift, Grace & Weber 1978): Cd = "
             f"{clift_cd(100):.3f}. Surface cell size in diameters: D / 2^(level + 1).")
    g_cd = g_w = None
    if len(fine3) == 3:
        n = [r["cells"] for r in fine3]
        # each level halves the cells at the sphere and in the wake regions: r = 2
        g_cd = gci([r["drag_coefficient"] for r in fine3], n, ratios=(2.0, 2.0))
        g_w = gci([r["wake_length_over_d"] for r in fine3], n, ratios=(2.0, 2.0))
        for g, lab in ((g_cd, "Cd"), (g_w, "L/D")):
            if "order" in g:
                notes += (f" {lab}: {g['convergence']} convergence on the three finest meshes "
                          f"(refinement ratio 2 near the sphere), observed order "
                          f"{g['order']:.1f}, extrapolated {g['extrapolated']:#.4g}, GCI_fine "
                          f"{100 * g['gci_fine']:.2f} %.")
            else:
                notes += f" {lab}: {g['convergence']} on the three finest meshes."
    write_table("sphere_mesh",
                ["surface level", "cells", "surface cell (D)", "iterations", "Cd",
                 "Cd vs standard curve (%)", "wake length L / D", "verdict", "solver time (s)"],
                rows, "Mesh study, 3D sphere at Re = 100 (simpleFoam, laminar, snappyHexMesh)",
                notes, digits={4: 4})
    (STUDIES / "sphere_gci.json").write_text(json.dumps({"cd": g_cd, "wake_length": g_w}, indent=1))
    if sweep:
        write_table("sphere_re",
                    ["Re", "Cd", "Cd standard curve", "difference (%)", "wake length L / D",
                     "verdict"],
                    [[r.get("reynolds_number"), r.get("drag_coefficient"),
                      clift_cd(r["reynolds_number"]),
                      100 * (r["drag_coefficient"] / clift_cd(r["reynolds_number"]) - 1),
                      r.get("wake_length_over_d"), r.get("verdict", "").split(":")[0]]
                     for r in sweep if r.get("drag_coefficient")],
                    "Drag coefficient and wake length of the sphere against the Reynolds number "
                    "(surface level 5)",
                    "The wake length is measured from the rear of the sphere to the point where the "
                    "velocity on the axis turns forward again; 0: no reversed flow on the axis.",
                    digits={1: 4, 2: 4})
    fig, axes = plt.subplots(1, 3, figsize=(7.6, 2.8))
    levels = np.array([r["parameters"]["surface_level"] for r in ok])
    for ax, key, lab, g in ((axes[0], "drag_coefficient", "Cd at Re = 100", g_cd),
                            (axes[1], "wake_length_over_d", "Wake length L / D at Re = 100", g_w)):
        y = np.array([r[key] for r in ok])
        ax.plot(levels, y, color=pl.SERIES[0], marker="o")
        ax.set_xticks(levels, [f"{lv}\n{r['cells'] / 1000:.0f}k" for lv, r in zip(levels, ok)])
        ax.set_xlabel("Surface level, cells")
        ax.set_title(lab, loc="left", fontsize=9)
        ax.set_xlim(levels.min() - 0.4, levels.max() + 1.6)
        if key == "drag_coefficient":
            pad = 0.1 * (y.max() - y.min())
            ax.set_ylim(min(y.min(), clift_cd(100)) - pad, y.max() + pad)
            pl.reference_line(ax, clift_cd(100), f"standard curve {clift_cd(100):.3f}")
        if g and "order" in g:
            ax.plot(levels.max() + 1.0, g["extrapolated"], marker="D", color=pl.SERIES[1], ms=4)
            below = key == "wake_length_over_d"      # above, it would touch the title
            ax.annotate("extrapolated", (levels.max() + 1.0, g["extrapolated"]),
                        xytext=(0, -7 if below else 7), textcoords="offset points", ha="center",
                        va="top" if below else "bottom", fontsize=8, color=pl.INK2)
    ax = axes[2]
    if sweep:
        re_s = np.array([r["reynolds_number"] for r in sweep if r.get("drag_coefficient")])
        cd_s = np.array([r["drag_coefficient"] for r in sweep if r.get("drag_coefficient")])
        rr = np.linspace(20, 200, 100)
        ax.plot(rr, clift_cd(rr), color=pl.INK2, lw=1.1, ls=(0, (6, 4)), label="standard curve")
        ax.plot(re_s, cd_s, color=pl.SERIES[0], marker="o", ls="none", label="simulation")
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xticks([20, 50, 100, 200], ["20", "50", "100", "200"])
        ax.set_yticks([0.8, 1, 1.5, 2, 3], ["0.8", "1", "1.5", "2", "3"])
        ax.xaxis.set_minor_locator(plt.NullLocator())
        ax.yaxis.set_minor_locator(plt.NullLocator())
        ax.set_xlabel("Re = U D / nu")
        ax.set_title("Cd against Re", loc="left")
        ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    pl.save(fig, FIG / "sphere_study")
    # mid-plane field at Re = 100 on the finest mesh
    name = fine3[0]["case"] if fine3 else ok[-1]["case"]
    f = DATA / f"{name}_midplane.csv"
    if f.exists():
        d = read_csv(f)
        tri = mtri.Triangulation(d["x"], d["y"])
        xc, yc = d["x"][tri.triangles].mean(axis=1), d["y"][tri.triangles].mean(axis=1)
        tri.set_mask(np.hypot(xc, yc) < 0.5)
        ux = d["Ux"]
        lo, hi = min(float(ux.min()), -0.05), max(float(ux.max()), 1.0)
        fig, ax = plt.subplots(figsize=(7.2, 2.9))
        ax.grid(False)
        m = ax.tricontourf(tri, ux, levels=np.concatenate([np.linspace(lo, 0, 9)[:-1],
                                                           np.linspace(0, hi, 25)]),
                           cmap=pl.DIVERGING, norm=pl.diverging_norm(lo, hi))
        ax.tricontour(tri, ux, levels=[0], colors=pl.INK, linewidths=0.8)
        ax.add_patch(plt.Circle((0, 0), 0.5, color="#bdbdbd", zorder=3))
        ax.set_aspect("equal")
        ax.set_xlim(-1.5, 4)
        ax.set_ylim(-1.4, 1.4)
        ax.set_xlabel("x / D")
        ax.set_ylabel("y / D")
        cb = fig.colorbar(m, ax=ax, pad=0.02, fraction=0.03, ticks=[lo, 0, 0.5, 1.0], format="%.2f")
        cb.set_label("Ux / U", color=pl.INK2)
        cb.outline.set_visible(False)
        w = next(r for r in ok if r["case"] == name)
        ax.set_title(f"Sphere at Re = 100, {w['cells'] / 1000:.0f}k cells: axial velocity on the "
                     f"mid-plane; black line Ux = 0 (wake {w['wake_length_over_d']:.2f} D)", loc="left",
                     fontsize=9)
        pl.save(fig, FIG / "sphere_velocity_field")


# --- heated cavity ------------------------------------------------------------------------

def draw_heated_field(ax, d: dict[str, np.ndarray], dt: float, lines: int = 5):
    """Temperature (blue: cold wall, red: hot wall) and stream lines of the heated cavity; the
    stream function is the horizontal velocity summed from the floor up."""
    n = int(round(np.sqrt(len(d["x"]))))
    x, y, t, ux, uy = (d[k].reshape(n, n) for k in ("x", "y", "T", "Ux", "Uy"))
    h, size = x[0, 1] - x[0, 0], n * (x[0, 1] - x[0, 0])
    # the walls close the picture: cell centres stop half a cell before them
    xs = np.concatenate([[0], x[0], [size]]) / size
    walls = np.pad(t, 1, mode="edge")
    walls[:, 0], walls[:, -1] = dt / 2, -dt / 2
    m = ax.contourf(xs, xs, walls / dt, levels=np.linspace(-0.5, 0.5, 21), cmap=pl.DIVERGING)
    psi = np.abs(np.cumsum(ux, axis=0) * h - ux * h / 2)
    c = ax.contour(xs, xs, np.pad(psi, 1), levels=psi.max() * (np.arange(lines) + 0.5) / lines,
                   colors=pl.INK, linewidths=0.8)
    line = max(c.allsegs[lines // 2], key=len)      # arrows on the line in the middle
    for side in ((0, 0.5), (0.5, 1), (1, 0.5), (0.5, 0)):
        k = int(np.argmin(np.hypot(*(line - side).T)))
        i, j = (np.clip((line[k] * n).astype(int), 0, n - 1))
        v = np.array([ux[j, i], uy[j, i]])
        v = 0.03 * v / np.hypot(*v)
        ax.annotate("", xy=line[k] + v, xytext=line[k] - v, arrowprops={
            "arrowstyle": "-|>", "color": pl.INK, "lw": 0.8, "mutation_scale": 9,
            "shrinkA": 0, "shrinkB": 0})
    ax.grid(False)
    ax.set_aspect("equal")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_xticks([])
    ax.set_yticks([])
    for s in ax.spines.values():
        s.set_visible(True)
    return m


def heated_cavity() -> None:
    mesh = sorted(load("heated_mesh"), key=lambda r: r["parameters"]["mesh_cells"])
    sweep = sorted(load("heated_ra"), key=lambda r: r["parameters"]["temperature_difference"])
    if not mesh or not sweep:
        return
    fine3 = mesh[::-1][:3]
    g = gci([r["nusselt_number"] for r in fine3], [r["cells"] for r in fine3])
    notes = ("Published value (de Vahl Davis 1983): 4.519. The Nusselt number is the heat that "
             "crosses the box divided by the heat that would cross still air.")
    if "order" in g:
        notes += (f" {g['convergence'].capitalize()} convergence on the three finest meshes, "
                  f"observed order {g['order']:.1f}, extrapolated {g['extrapolated']:#.4g}, "
                  f"GCI_fine {100 * g['gci_fine']:.2f} %.")
    write_table("heated_mesh",
                ["mesh", "cells", "Nusselt number", "difference (%)", "iterations", "verdict",
                 "solver time (s)"],
                [["{0} x {0}".format(r["parameters"]["mesh_cells"]), r["cells"],
                  r["nusselt_number"], 100 * r["nusselt_error"], r["iterations"],
                  r["verdict"].split(":")[0], r["execution_time_s"]] for r in mesh],
                "Mesh study, heated cavity at Ra = 1e5 (buoyantBoussinesqSimpleFoam)", notes,
                digits={2: 4, 3: 2})
    (STUDIES / "heated_gci.json").write_text(json.dumps(g, indent=1))
    write_table("heated_ra",
                ["Ra", "temperature difference (K)", "Nusselt number", "published",
                 "difference (%)", "largest vertical velocity", "published velocity",
                 "velocity difference (%)",
                 "iterations", "verdict"],
                [[f"{r['rayleigh_number']:.0e}".replace("e+0", "e"),
                  r["parameters"]["temperature_difference"], r["nusselt_number"],
                  r["nusselt_reference"], 100 * r["nusselt_error"], r["v_max"],
                  r["v_max_reference"], 100 * r["v_max_error"], r["iterations"],
                  r["verdict"].split(":")[0]] for r in sweep],
                "Heated cavity against de Vahl Davis (1983), 160 x 160 cells",
                "Average Nusselt number of the hot wall; largest vertical velocity on the line at "
                "mid-height, multiplied by L / a (a: thermal diffusivity). Air, Prandtl number 0.71.",
                digits={2: 4, 3: 4, 4: 2, 5: 4, 6: 4, 7: 2})
    # the empty columns keep the names of the walls apart
    fig, axes = plt.subplots(1, 5, figsize=(7.6, 2.75), width_ratios=[1, 0.06, 1, 0.12, 1.2])
    axes[1].set_visible(False)
    axes[3].set_visible(False)
    axes = axes[[0, 2, 4]]
    for ax, r in ((axes[0], sweep[0]), (axes[1], sweep[-1])):
        dt = r["parameters"]["temperature_difference"]
        m = draw_heated_field(ax, read_csv(DATA / f"{r['case']}_fields.csv"), dt)
        ax.set_title(f"{dt:g} K (Ra = {10 ** round(math.log10(r['rayleigh_number'])):,})"
                     .replace(",", " "), loc="left", fontsize=9)
        ax.set_ylabel("hot wall", fontsize=8.5)
        ax.yaxis.set_label_coords(-0.04, 0.5)
        ax.text(1.04, 0.5, "cold wall", rotation=270, va="center", ha="left", fontsize=8.5,
                color=pl.INK2, transform=ax.transAxes)
    cb = fig.colorbar(m, ax=list(axes[:2]), orientation="horizontal", fraction=0.05, pad=0.06,
                      ticks=[-0.5, 0, 0.5])
    cb.ax.set_xticklabels(["cold", "temperature", "hot"])
    cb.outline.set_visible(False)
    ax = axes[2]
    ra = np.array([r["rayleigh_number"] for r in sweep])
    ax.plot(ra, [r["nusselt_number"] for r in sweep], color=pl.SERIES[0], marker="o",
            label="our simulations")
    ax.plot(ra, [r["nusselt_reference"] for r in sweep], marker="o", ls="none", ms=10, mfc="none",
            mec=pl.INK, mew=1.0, label="published values")
    ax.set_xscale("log")
    ax.xaxis.set_minor_locator(plt.NullLocator())
    ax.set_ylim(0, 10)
    ax.set_xlabel("Rayleigh number")
    ax.set_title("Nusselt number", loc="left", fontsize=9)
    ax.legend(loc="upper left", fontsize=8)
    pl.save(fig, FIG / "heated_cavity")


# --- tools -----------------------------------------------------------------------------

def tool_table() -> None:
    import asyncio
    from mcp import Client
    from openfoam_agent.server import mcp

    async def go():
        async with Client(mcp) as c:
            return (await c.list_tools()).tools
    tools = asyncio.run(go())
    def first_sentence(text: str) -> str:
        text = " ".join(text.split())
        m = re.search(r"(?<!e\.g)(?<!i\.e)\.(\s|$)", text)
        return text[:m.start()] if m else text
    rows = [[t.name, ", ".join(t.input_schema.get("properties", {})), first_sentence(t.description)]
            for t in tools]
    write_table("mcp_tools", ["tool", "arguments", "purpose"], rows,
                f"The {len(rows)} tools of the openfoam MCP server",
                wrap={1: "3.2cm", 2: "7.6cm"})


def main() -> None:
    FIG.mkdir(parents=True, exist_ok=True)
    for step in (tolerance_study, velocity_sweep, mesh_study, relaxation_study, relaxation_u10,
                 turbulence_models,
                 pitz_fields_and_residuals, cavity, dambreak, sphere, heated_cavity, tool_table):
        try:
            step()
            print("ok   ", step.__name__)
        except Exception as exc:
            print("FAIL ", step.__name__, f"{type(exc).__name__}: {exc}")
            raise


if __name__ == "__main__":
    main()
