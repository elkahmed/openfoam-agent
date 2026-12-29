"""Post-processing: fields, reattachment length, profiles, exports and plots."""
from __future__ import annotations

import csv
import re
from pathlib import Path

import matplotlib.ticker as mticker
import matplotlib.tri as mtri
import numpy as np

from . import docker, history
from . import foamdict as fd
from . import plotting as pl
from .case import case_dir, _time_dirs
from .checks import key_quantity_series, solver_log
from .errors import FoamAgentError
from .templates import HEATED_SIZE, SPHERE_DIAMETER, STEP_HEIGHT, load_meta

plt = pl.plt


def latest_time(path: Path) -> str:
    times = _time_dirs(path)
    if not times or (len(times) == 1 and float(times[0]) == 0):
        raise FoamAgentError("no results: run the solver first")
    return times[-1]


def _postprocess(name: str, need_wall_shear: bool = False, need_yplus: bool = False) -> str:
    """Write cell centres (and wall shear stress / y+) for the latest time, once."""
    path = case_dir(name)
    t = latest_time(path)
    tdir = path / t
    cmds = []
    if not (tdir / "C").exists():
        cmds.append("postProcess -func writeCellCentres -latestTime > log.writeCellCentres 2>&1")
    app = fd.get(fd.parse((path / "system/controlDict").read_text()), "application")
    if need_wall_shear and not (tdir / "wallShearStress").exists():
        cmds.append(f"{app} -postProcess -func wallShearStress -latestTime > log.wallShearStress 2>&1")
    if need_yplus and not (tdir / "yPlus").exists():
        cmds.append(f"{app} -postProcess -func yPlus -latestTime > log.yPlus 2>&1")
    if cmds:
        docker.run("; ".join(cmds), case=name, timeout=900)
    if not (tdir / "C").exists():
        raise FoamAgentError("could not write cell centres (see log.writeCellCentres)")
    return t


def read_fields(name: str, fields=("U", "p")) -> dict:
    """Cell-centre coordinates and fields at the latest time."""
    path = case_dir(name)
    t = _postprocess(name)
    out = {"time": t, "C": fd.read_internal_field(path / t / "C")}
    for f in fields:
        if (path / t / f).exists():
            out[f] = fd.read_internal_field(path / t / f)
    return out


def _pitz_triangulation(C: np.ndarray) -> mtri.Triangulation:
    x, y = C[:, 0], C[:, 1]
    tri = mtri.Triangulation(x, y)
    xc, yc = x[tri.triangles].mean(axis=1), y[tri.triangles].mean(axis=1)
    tri.set_mask((xc < 0) & (yc < 0))  # no cells below the step, upstream of it
    return tri


CONTRACTION_START = 0.206  # m: end of the straight lower wall, start of the contraction


_FUNCTIONS = "FoamFile {{ version 2.0; format ascii; class dictionary; object {obj}; }}\n" \
    "functions\n{{\n{body}}}\n"


def _sample(name: str, obj: str, body: str, fields: str) -> Path:
    """Run one sampling function object (system/<obj>) on the latest time and return its
    output folder postProcessing/<obj>/<time>."""
    path = case_dir(name)
    t = latest_time(path)
    (path / "system" / obj).write_text(_FUNCTIONS.format(obj=obj, body=body))
    docker.run(f"postProcess -dict system/{obj} -fields '({fields})' -latestTime "
               f"> log.{obj} 2>&1", case=name, timeout=900)
    out = path / "postProcessing" / obj / t
    if not out.is_dir():
        raise FoamAgentError(f"sampling failed (see log.{obj} in the case)")
    return out


def _raw(path: Path) -> np.ndarray:
    return np.array([[float(x) for x in line.split()] for line in open(path)
                     if line.strip() and not line.startswith("#")])


_AXIS = """    wakeAxis
    {{
        type            sets;
        libs            (sampling);
        writeControl    writeTime;
        interpolationScheme cellPoint;
        setFormat       raw;
        fields          (U);
        sets
        {{
            axis {{ type uniform; axis x; start ({r:g} 0 0); end ({end:g} 0 0); nPoints {n}; }}
        }}
    }}
"""


def sphere_wake(name: str) -> dict:
    """Length of the recirculation (wake) behind the sphere and drag coefficient.

    The axial velocity is sampled on the axis behind the sphere; the wake closes where it turns
    from backward to forward again. Cd is the last value of the forceCoeffs monitor."""
    path = case_dir(name)
    r = SPHERE_DIAMETER / 2
    out_dir = _sample(name, "wakeAxis", _AXIS.format(r=r, end=r + 10 * SPHERE_DIAMETER, n=2001), "U")
    data = _raw(out_dir / "axis_U.xy")
    x, ux = data[:, 0], data[:, 1]
    uin = fd.parse_uniform(fd.get(fd.parse((path / "0/U").read_text()), "boundaryField/inlet/value"))
    uref = uin[0] if isinstance(uin, list) and uin[0] else 1.0
    out = {"case": name, "time": out_dir.name, "diameter_m": SPHERE_DIAMETER,
           "method": "axial velocity sampled on the axis behind the sphere; the wake closes "
                     "where it turns from backward to forward again",
           "min_axial_velocity_over_U": round(float(ux.min() / uref), 4)}
    back = np.where((ux[:-1] < 0) & (ux[1:] >= 0))[0]
    if ux[0] >= 0 and not (ux < 0).any():
        out.update(wake_length_m=0.0, wake_length_over_diameter=0.0,
                   note="no backflow behind the sphere: the flow does not separate")
    elif len(back) == 0:
        out.update(wake_length_m=None, note="the wake does not close within 10 diameters")
    else:
        i = back[0]
        xc = x[i] - ux[i] * (x[i + 1] - x[i]) / (ux[i + 1] - ux[i])
        out.update(wake_closure_x_m=round(float(xc), 4), wake_length_m=round(float(xc - r), 4),
                   wake_length_over_diameter=round(float((xc - r) / SPHERE_DIAMETER), 4))
    cd = key_quantity_series(name).get("drag_coefficient")
    if cd is not None:
        out["drag_coefficient"] = round(float(cd["y"][-1]), 5)
    nu = fd.to_float(fd.get(fd.parse((path / "constant/transportProperties").read_text()), "nu"))
    if nu:
        out["reynolds_number"] = round(uref * SPHERE_DIAMETER / nu, 3)
    res = path / "results"
    res.mkdir(exist_ok=True)
    np.savetxt(res / "wake_axis_Ux.csv", np.column_stack([x, ux]), delimiter=",",
               header="x_m,Ux_m_s", comments="", fmt="%.6g")
    out["axis_csv"] = str(res / "wake_axis_Ux.csv")
    history.record(name, "compute_reattachment", wake_length_m=out.get("wake_length_m"),
                   drag_coefficient=out.get("drag_coefficient"))
    return out


_SLICE = """    midPlane
    {
        type            surfaces;
        libs            (sampling);
        writeControl    writeTime;
        surfaceFormat   raw;
        fields          (U);
        interpolationScheme cellPoint;
        surfaces
        {
            z0 { type cuttingPlane; point (0 0 0); normal (0 0 1); interpolate true; }
        }
    }
"""


def sphere_slice(name: str) -> np.ndarray:
    """Velocity on the plane z = 0 through the sphere: columns x y z Ux Uy Uz."""
    return _raw(_sample(name, "midPlane", _SLICE, "U") / "U_z0.raw")


def plot_sphere(name: str, out_dir: Path, xlim=(-1.5, 4.0), ylim=(-1.5, 1.5)) -> list[str]:
    """Axial velocity on the mid-plane z = 0, with the outline of the backflow region."""
    path = case_dir(name)
    d = sphere_slice(name)
    uin = fd.parse_uniform(fd.get(fd.parse((path / "0/U").read_text()), "boundaryField/inlet/value"))
    uref = uin[0] if isinstance(uin, list) and uin[0] else 1.0
    keep = (d[:, 0] > xlim[0] - 0.5) & (d[:, 0] < xlim[1] + 0.5) & (np.abs(d[:, 1]) < ylim[1] + 0.5)
    d = d[keep]
    tri = mtri.Triangulation(d[:, 0], d[:, 1])
    xc, yc = d[tri.triangles, 0].mean(axis=1), d[tri.triangles, 1].mean(axis=1)
    tri.set_mask(np.hypot(xc, yc) < SPHERE_DIAMETER / 2)
    ux = d[:, 3] / uref
    # backflow is ten times slower than the stream: each arm of the colour map gets its range
    lo, hi = min(float(np.nanmin(ux)), -0.05), max(float(np.nanmax(ux)), 1.0)
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    ax.grid(False)
    m = ax.tricontourf(tri, ux, levels=np.concatenate([np.linspace(lo, 0, 9)[:-1],
                                                       np.linspace(0, hi, 25)]),
                       cmap=pl.DIVERGING, norm=pl.diverging_norm(lo, hi))
    ax.tricontour(tri, ux, levels=[0], colors=pl.INK, linewidths=0.8)
    ax.add_patch(plt.Circle((0, 0), SPHERE_DIAMETER / 2, color="#bdbdbd", zorder=3))
    ax.set_aspect("equal")
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    cb = fig.colorbar(m, ax=ax, pad=0.02, fraction=0.03,
                      ticks=[lo, 0, 0.5, 1.0], format="%.2f")
    cb.set_label("Ux / U", color=pl.INK2)
    cb.outline.set_visible(False)
    ax.set_title("Axial velocity on the mid-plane; black line: Ux = 0", loc="left")
    return pl.save(fig, out_dir / "velocity_field")


def compute_reattachment(name: str) -> dict:
    """Reattachment length of the recirculation zone behind the step (pitzDaily), or length of
    the wake behind the sphere (sphere, see sphere_wake).

    The point where the wall shear stress along the lower wall changes sign, i.e. where the
    near-wall flow turns from backward to forward again. The whole lower wall downstream of
    the step is searched, including the inclined wall of the contraction (tangential stress)."""
    path = case_dir(name)
    template = load_meta(path).get("template")
    if template == "sphere":
        return sphere_wake(name)
    if template != "pitzDaily":
        raise FoamAgentError("compute_reattachment applies to the pitzDaily (backward-facing "
                             "step) and sphere cases")
    t = _postprocess(name, need_wall_shear=True)
    try:
        cf = fd.read_boundary_value(path / t / "C", "lowerWall")
        tau = fd.read_boundary_value(path / t / "wallShearStress", "lowerWall")
    except (FileNotFoundError, ValueError) as exc:
        raise FoamAgentError(f"wall shear stress not available: {exc}") from None
    # faces downstream of the step (not the step face at x = 0 nor the inlet channel at y = 0)
    sel = (cf[:, 0] > 1e-5) & (cf[:, 1] < -1e-3)
    order = np.argsort(cf[sel, 0])
    x, y = cf[sel, 0][order], cf[sel, 1][order]
    tx, ty = np.gradient(x), np.gradient(y)
    norm = np.hypot(tx, ty)
    tx, ty = tx / norm, ty / norm
    tt = tau[sel][order, 0] * tx + tau[sel][order, 1] * ty     # stress along the wall
    # sign of the stress inside the main recirculation bubble (x ~ 2-3 h)
    inside = (x > 2 * STEP_HEIGHT) & (x < 3 * STEP_HEIGHT)
    s_rec = np.sign(np.median(tt[inside]))
    crossings = np.where((np.sign(tt[:-1]) == s_rec) & (np.sign(tt[1:]) == -s_rec))[0]
    crossings = crossings[x[crossings] > 2 * STEP_HEIGHT]
    out = {"case": name, "time": t, "step_height_m": STEP_HEIGHT,
           "method": "sign change of the wall shear stress along the lower wall downstream of the step"}
    if len(crossings) == 0:
        out.update(reattachment_x_m=None, note="no reattachment on the lower wall: the "
                   "recirculation extends to the outlet")
    else:
        i = crossings[0]
        xr = x[i] - tt[i] * (x[i + 1] - x[i]) / (tt[i + 1] - tt[i])
        out.update(reattachment_x_m=round(float(xr), 5),
                   reattachment_over_step_height=round(float(xr / STEP_HEIGHT), 3),
                   on_contraction_wall=bool(xr > CONTRACTION_START))
        if xr > CONTRACTION_START:
            out["note"] = ("the flow reattaches on the inclined wall of the contraction "
                           f"(x > {CONTRACTION_START} m), not on the straight wall")
    res = path / "results"
    res.mkdir(exist_ok=True)
    with open(res / "wall_shear_lowerWall.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["x_m", "y_m", "tau_x_m2s2", "tau_along_wall_m2s2"])
        w.writerows(zip(x.round(6), y.round(6), tau[sel][order, 0], tt))
    out["wall_shear_csv"] = str(res / "wall_shear_lowerWall.csv")
    history.record(name, "compute_reattachment", reattachment_x_m=out.get("reattachment_x_m"))
    return out


def sample_profiles(name: str, x_positions=(0.02, 0.05, 0.1, 0.2), n: int = 200) -> dict:
    """Ux / U_inlet along vertical lines x = const (pitzDaily)."""
    path = case_dir(name)
    data = read_fields(name, ("U",))
    C, U = data["C"], data["U"]
    uin = fd.parse_uniform(fd.get(fd.parse((path / "0/U").read_text()), "boundaryField/inlet/value"))
    uref = uin[0] if isinstance(uin, list) else float(np.max(U[:, 0]))
    tri = _pitz_triangulation(C)
    interp = mtri.LinearTriInterpolator(tri, U[:, 0] / uref)
    ys = np.linspace(-STEP_HEIGHT * 0.999, STEP_HEIGHT * 0.999, n)
    profiles = {}
    for xs in x_positions:
        v = interp(np.full_like(ys, xs), ys)
        profiles[float(xs)] = np.ma.filled(v, np.nan)
    return {"y": ys, "profiles": profiles, "u_ref": uref}


# --- plots -----------------------------------------------------------------------

def plot_residuals(name: str, path_stem) -> list[str]:
    _, log = solver_log(name)
    steady = True
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    for f, series in log.residuals.items():
        t, r = zip(*series)
        ax.semilogy(t, r, color=pl.FIELD_COLORS.get(f, pl.INK2), label=f)
        steady = steady and float(t[-1]).is_integer()
    ax.set_xlabel("Iteration" if steady else "Time (s)")
    ax.set_ylabel("Initial residual")
    ax.legend(ncol=min(6, len(log.residuals)), loc="upper right")
    ax.set_title("Residual history", loc="left")
    return pl.save(fig, path_stem)


def plot_key_quantities(name: str, path_stem) -> list[str]:
    series = key_quantity_series(name)
    if not series:
        return []
    keys = [k for k in series if not k.endswith("_imbalance_pct")] or list(series)
    s = series[keys[0]]
    fig, ax = plt.subplots(figsize=(6.4, 2.8))
    ax.plot(s["x"], s["y"], color=pl.SERIES[0])
    ax.set_xlabel("Iteration" if np.allclose(np.asarray(s["x"]) % 1, 0) else "Time (s)")
    ax.set_ylabel(f"{s['label']} ({s['unit']})")
    ax.set_title(f"Monitored key quantity: {s['label']}", loc="left")
    return pl.save(fig, path_stem)


def plot_pitz_fields(name: str, out_dir: Path) -> list[str]:
    data = read_fields(name, ("U", "p"))
    C, U, p = data["C"], data["U"], data["p"]
    path = case_dir(name)
    uin = fd.parse_uniform(fd.get(fd.parse((path / "0/U").read_text()), "boundaryField/inlet/value"))
    uref = uin[0] if isinstance(uin, list) else float(np.max(U[:, 0]))
    tri = _pitz_triangulation(C)
    files = []
    ux = U[:, 0] / uref
    fig, ax = plt.subplots(figsize=(7.0, 1.9))
    ax.grid(False)
    levels = np.linspace(min(-0.3, ux.min()), max(1.2, ux.max()), 41)
    cf = ax.tricontourf(tri, ux, levels=levels, cmap=pl.DIVERGING,
                        norm=pl.diverging_norm(levels[0], levels[-1]))
    ax.tricontour(tri, ux, levels=[0], colors=pl.INK, linewidths=0.9)
    ax.set_aspect("equal")
    ax.set_xlim(C[:, 0].min(), 0.29)
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    cb = fig.colorbar(cf, ax=ax, pad=0.01, fraction=0.03, ticks=[-0.3, 0, 0.5, 1.0])
    cb.set_label("$U_x/U_{in}$", color=pl.INK2)
    cb.outline.set_visible(False)
    ax.set_title(f"Streamwise velocity, $U_{{in}}$ = {uref:g} m/s (black line: $U_x$ = 0)",
                 loc="left")
    files += pl.save(fig, out_dir / "velocity_field")
    fig, ax = plt.subplots(figsize=(7.0, 1.9))
    ax.grid(False)
    cf = ax.tricontourf(tri, p, levels=mticker.MaxNLocator(40).tick_values(p.min(), p.max()),
                        cmap=pl.SEQUENTIAL)
    ax.set_aspect("equal")
    ax.set_xlim(C[:, 0].min(), 0.29)
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    cb = fig.colorbar(cf, ax=ax, pad=0.01, fraction=0.03, ticks=mticker.MaxNLocator(5))
    cb.set_label("p (m$^2$/s$^2$)", color=pl.INK2)
    cb.outline.set_visible(False)
    ax.set_title("Kinematic pressure (relative to the outlet, p = 0)", loc="left")
    files += pl.save(fig, out_dir / "pressure_field")
    return files


def cavity_grid(C: np.ndarray, U: np.ndarray, L: float = 0.1):
    """Velocity on the uniform n x n cavity grid (cell indices from the centres, which are
    written with 6 significant digits, so equal coordinates may differ in the last digit)."""
    n = int(round(np.sqrt(len(C))))
    h = L / n
    i = np.clip(np.floor(C[:, 0] / h).astype(int), 0, n - 1)
    j = np.clip(np.floor(C[:, 1] / h).astype(int), 0, n - 1)
    ux, uy = np.full((n, n), np.nan), np.full((n, n), np.nan)
    ux[j, i], uy[j, i] = U[:, 0], U[:, 1]
    return ux, uy, (np.arange(n) + 0.5) * h


def plot_cavity(name: str, out_dir: Path) -> list[str]:
    data = read_fields(name, ("U", "p"))
    C, U = data["C"], data["U"]
    ux, uy, xs = cavity_grid(C, U)
    ys = xs
    speed = np.hypot(ux, uy)
    fig, ax = plt.subplots(figsize=(3.6, 3.2))
    ax.grid(False)
    m = ax.pcolormesh(xs, ys, speed, cmap=pl.SEQUENTIAL, shading="gouraud")
    # no streamlines in the nearly still corner eddies: a closed loop smaller than the
    # streamplot grid is traced again and again and turns into a blot
    slow = speed < 0.01 * np.nanmax(speed)
    ax.streamplot(xs, ys, np.ma.masked_where(slow, ux), np.ma.masked_where(slow, uy),
                  color=pl.INK, linewidth=0.5, density=1.1, arrowsize=0.6)
    ax.set_aspect("equal")
    ax.set_xlim(0, 0.1)
    ax.set_ylim(0, 0.1)
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    cb = fig.colorbar(m, ax=ax, pad=0.02, fraction=0.05)
    cb.set_label("|U| (m/s)", color=pl.INK2)
    cb.outline.set_visible(False)
    ax.set_title("Velocity magnitude and streamlines", loc="left")
    return pl.save(fig, out_dir / "velocity_field")


def plot_heated_cavity(name: str, out_dir: Path) -> list[str]:
    """Temperature and streamlines in the heated cavity (hot wall on the left)."""
    path = case_dir(name)
    data = read_fields(name, ("U", "T"))
    ux, uy, xs = cavity_grid(data["C"], data["U"], HEATED_SIZE)
    hot, cold = (fd.parse_uniform(fd.get(fd.parse((path / "0/T").read_text()),
                                         f"boundaryField/{p}/value"))
                 for p in ("hotWall", "coldWall"))
    tri = mtri.Triangulation(data["C"][:, 0], data["C"][:, 1])
    fig, ax = plt.subplots(figsize=(3.9, 3.2))
    ax.grid(False)
    m = ax.tricontourf(tri, data["T"] - (hot + cold) / 2, cmap=pl.DIVERGING,
                       levels=np.linspace(-(hot - cold) / 2, (hot - cold) / 2, 21))
    ax.streamplot(xs, xs, ux, uy, color=pl.INK, linewidth=0.5, density=0.9, arrowsize=0.6)
    ax.set_aspect("equal")
    ax.set_xlim(0, HEATED_SIZE)
    ax.set_ylim(0, HEATED_SIZE)
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    cb = fig.colorbar(m, ax=ax, pad=0.02, fraction=0.05, ticks=mticker.MaxNLocator(5))
    cb.set_label(f"T - {(hot + cold) / 2:g} (K)", color=pl.INK2)
    cb.outline.set_visible(False)
    ax.set_title("Temperature and streamlines", loc="left")
    return pl.save(fig, out_dir / "temperature_field")


def plot_dambreak(name: str, out_dir: Path) -> list[str]:
    data = read_fields(name, ("alpha.water",))
    C, a = data["C"], data["alpha.water"]
    fig, ax = plt.subplots(figsize=(3.6, 3.4))
    ax.grid(False)
    tri = mtri.Triangulation(C[:, 0], C[:, 1])
    xc, yc = C[tri.triangles, 0].mean(axis=1), C[tri.triangles, 1].mean(axis=1)
    tri.set_mask((xc > 0.2920) & (xc < 0.3160) & (yc < 0.048))  # the obstacle
    m = ax.tricontourf(tri, np.clip(a, 0, 1), levels=pl.fraction_levels(21), cmap=pl.SEQUENTIAL)
    ax.set_aspect("equal")
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    cb = fig.colorbar(m, ax=ax, pad=0.02, fraction=0.05, ticks=[0, 0.5, 1])
    cb.set_label("alpha.water", color=pl.INK2)
    cb.outline.set_visible(False)
    ax.set_title(f"Water fraction at t = {data['time']} s", loc="left")
    return pl.save(fig, out_dir / "water_fraction")


# --- export ----------------------------------------------------------------------

def export_results(name: str, formats=("png", "csv")) -> dict:
    """Write results to <case>/results: png plots, csv tables, and/or a VTK export."""
    path = case_dir(name)
    template = load_meta(path).get("template")
    out_dir = path / "results"
    out_dir.mkdir(exist_ok=True)
    formats = [f.lower() for f in formats]
    unknown = set(formats) - {"png", "csv", "vtk"}
    if unknown:
        raise FoamAgentError(f"unknown format(s) {sorted(unknown)}: use png, csv, vtk")
    files: list[str] = []
    if "csv" in formats:
        names = [f for f in ("U", "p", "k", "epsilon", "omega", "nut", "alpha.water", "p_rgh", "T")]
        data = read_fields(name, names)
        cols, header = [data["C"][:, 0], data["C"][:, 1]], ["x", "y"]
        for f in names:
            if f in data and isinstance(data[f], np.ndarray):
                if data[f].ndim == 2:
                    cols += [data[f][:, 0], data[f][:, 1]]
                    header += [f + "x", f + "y"]
                else:
                    cols.append(data[f])
                    header.append(f)
        fpath = out_dir / f"fields_t{data['time']}.csv"
        np.savetxt(fpath, np.column_stack(cols), delimiter=",", header=",".join(header),
                   comments="", fmt="%.6g")
        files.append(str(fpath))
        _, log = solver_log(name)
        rpath = out_dir / "residuals.csv"
        with open(rpath, "w", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["field", "time_or_iteration", "initial_residual"])
            for fld, series in log.residuals.items():
                w.writerows((fld, t, r) for t, r in series)
        files.append(str(rpath))
        for key, s in key_quantity_series(name).items():
            kpath = out_dir / f"monitor_{key}.csv"
            np.savetxt(kpath, np.column_stack([s["x"], s["y"]]), delimiter=",",
                       header=f"time_or_iteration,{key}_{s['unit']}", comments="", fmt="%.8g")
            files.append(str(kpath))
        if template == "pitzDaily":
            prof = sample_profiles(name)
            ppath = out_dir / "profiles_Ux_over_Uin.csv"
            xs = list(prof["profiles"])
            np.savetxt(ppath, np.column_stack([prof["y"]] + [prof["profiles"][x] for x in xs]),
                       delimiter=",", header="y," + ",".join(f"x={x:g}" for x in xs),
                       comments="", fmt="%.6g")
            files.append(str(ppath))
    if "png" in formats:
        files += plot_residuals(name, out_dir / "residuals")
        files += plot_key_quantities(name, out_dir / "key_quantity")
        if template == "pitzDaily":
            files += plot_pitz_fields(name, out_dir)
        elif template == "cavity":
            files += plot_cavity(name, out_dir)
        elif template == "damBreak":
            files += plot_dambreak(name, out_dir)
        elif template == "sphere":
            files += plot_sphere(name, out_dir)
        elif template == "heatedCavity":
            files += plot_heated_cavity(name, out_dir)
    if "vtk" in formats:
        proc = docker.run("foamToVTK -latestTime > log.foamToVTK 2>&1; echo RC $?", case=name)
        if "RC 0" not in proc.stdout:
            raise FoamAgentError("foamToVTK failed: see log.foamToVTK")
        files.append(str(path / "VTK"))
    files = [f for f in files if not f.endswith(".pdf")] + [f for f in files if f.endswith(".pdf")]
    history.record(name, "export_results", formats=formats, n_files=len(files))
    return {"case": name, "files": [str(Path(f).relative_to(path)) if str(f).startswith(str(path))
                                    else f for f in files], "folder": str(out_dir)}


def yplus_summary(name: str) -> dict:
    """y+ on the walls at the latest time (min / max / average per wall patch)."""
    path = case_dir(name)
    _postprocess(name, need_yplus=True)
    log = (path / "log.yPlus").read_text(errors="replace") if (path / "log.yPlus").exists() else ""
    out = {}
    for patch, mn, mx, av in re.findall(r"patch (\w+) y\+ : min = ([\d.eE+-]+), max = ([\d.eE+-]+), "
                                        r"average = ([\d.eE+-]+)", log):
        out[patch] = {"min": float(mn), "max": float(mx), "average": float(av)}
    return out
