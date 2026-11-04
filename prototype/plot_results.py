"""Plots for the pitzDaily runs: residual history, U/Uin field, velocity profiles,
plus the reattachment length of the recirculation zone."""
import json
import re
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.tri as mtri
import numpy as np

import foam_tools as ft

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ft.RUNS / "figures"
OUT.mkdir(parents=True, exist_ok=True)
plt.rcParams.update({"font.size": 16, "axes.grid": True, "grid.alpha": 0.3})
FIELD_COLORS = dict(zip(("Ux", "Uy", "p", "k", "epsilon"),
                        ("tab:blue", "tab:orange", "tab:green", "tab:red", "tab:purple")))


def read_internal_field(path: Path) -> np.ndarray:
    """Read a nonuniform internalField (scalar or vector) from an ASCII file."""
    text = path.read_text()
    m = re.search(r"internalField\s+nonuniform\s+List<(\w+)>\s*(\d+)\s*\(", text)
    n, body = int(m.group(2)), text[m.end():]
    if m.group(1) == "vector":
        vals = re.findall(r"\(([^()]+)\)", body)[:n]
        return np.array([[float(x) for x in v.split()] for v in vals])
    return np.array(body.split(")")[0].split(), dtype=float)[:n]


def latest_time(case: str) -> Path:
    dirs = [p for p in (ft.RUNS / case).iterdir() if p.name.isdigit() and p.name != "0"]
    return max(dirs, key=lambda p: int(p.name))


summary = json.loads((ft.RUNS / "summary.json").read_text())

# 1. Residual history of every run (solid = first run, dashed = second)
fig, ax = plt.subplots(figsize=(9, 5.6), dpi=200)
for run, ls in zip(summary, ["-", "--"]):
    hist = ft.analyze_log(run["case"])["residual_history"]
    for field, color in FIELD_COLORS.items():
        it, r = zip(*hist[field])
        ax.semilogy(it, r, ls, color=color, lw=1.6, label=field if ls == "-" else None)
ax.axhline(1e-3, color="k", lw=1, ls=":")
ax.text(5, 1.2e-3, "tolerance U, k, epsilon = 1e-3", fontsize=13)
ax.set_xlabel("Iteration")
ax.set_ylabel("Initial residual")
ax.set_title("Residuals (solid: 10 m/s, dashed: 15 m/s)", fontsize=16)
ax.legend(ncol=5, loc="upper right", fontsize=12)
fig.tight_layout()
fig.savefig(OUT / "residuals.png")

# 2. U/Uin field of the last run
run = summary[-1]
case, uin = run["case"], run["inlet_velocity"][0]
t = latest_time(case)
C, U = read_internal_field(t / "C"), read_internal_field(t / "U")
x, y, ux = C[:, 0], C[:, 1], U[:, 0] / uin
tri = mtri.Triangulation(x, y)
xc, yc = x[tri.triangles].mean(axis=1), y[tri.triangles].mean(axis=1)
# drop triangles that bridge the step corner (no cells there)
tri.set_mask((xc < 0) & (yc < 0))
levels = np.linspace(-0.3, 1.2, 31)
fig, ax = plt.subplots(figsize=(12, 3.4), dpi=200)
ax.grid(False)
cf = ax.tricontourf(tri, ux, levels=levels, cmap="coolwarm", extend="both")
ax.tricontour(tri, ux, levels=[0], colors="k", linewidths=1.2)
ax.set_aspect("equal")
ax.set_xlim(x.min(), 0.29)
ax.set_xlabel("x (m)")
ax.set_ylabel("y (m)")
cb = fig.colorbar(cf, ax=ax, pad=0.01, ticks=[-0.3, 0, 0.5, 1.0])
cb.set_label("Ux / Uin")
fig.tight_layout()
fig.savefig(OUT / "field.png", bbox_inches="tight", pad_inches=0.08)

# 2b. Same field without axes, used as a banner on the title slide
fig = plt.figure(figsize=(12, 1.95), dpi=200)
ax = fig.add_axes([0, 0, 1, 1])
ax.tricontourf(tri, ux, levels=levels, cmap="coolwarm", extend="both")
ax.tricontour(tri, ux, levels=[0], colors="k", linewidths=1.0)
ax.set_xlim(x.min(), 0.29)
ax.set_ylim(-0.0254, 0.0254)
ax.axis("off")
fig.savefig(OUT / "banner.png")

# 3. Normalised velocity profiles at x stations, both runs
stations = [0.02, 0.05, 0.1, 0.2]
ys = np.linspace(-0.025, 0.025, 200)
fig, axes = plt.subplots(1, len(stations), figsize=(9, 5.6), dpi=200, sharey=True)
for run, ls, color in zip(summary, ["-", "--"], ["tab:blue", "tab:orange"]):
    t = latest_time(run["case"])
    U = read_internal_field(t / "U")  # same mesh for every run: reuse `tri`
    uin = run["inlet_velocity"][0]
    interp = mtri.LinearTriInterpolator(tri, U[:, 0] / uin)
    for ax, xs in zip(axes, stations):
        ax.plot(interp(np.full_like(ys, xs), ys), ys, ls, lw=2, color=color,
                label=f"{uin:g} m/s")
for ax, xs in zip(axes, stations):
    ax.axvline(0, color="k", lw=0.8, ls=":")
    ax.set_title(f"x = {xs:g} m", fontsize=15)
    ax.set_xlabel("Ux / Uin")
axes[0].set_ylabel("y (m)")
axes[0].legend(fontsize=12, loc="lower right")
fig.tight_layout()
fig.savefig(OUT / "profiles.png")
print("figures written to", OUT)

# 4. Reattachment point: where Ux changes sign in the first cell layer above the lower wall
STEP_HEIGHT = 0.0254  # m
for run in summary:
    t = latest_time(run["case"])
    C, U = read_internal_field(t / "C"), read_internal_field(t / "U")
    sel = (C[:, 0] > 0.001) & (C[:, 0] < 0.206)
    layer = sel & (C[:, 1] < C[sel, 1].min() + 2e-4)
    order = np.argsort(C[layer, 0])
    xl, ul = C[layer, 0][order], U[layer, 0][order]
    i = np.where((ul[:-1] < 0) & (ul[1:] >= 0))[0][-1]
    xr = xl[i] - ul[i] * (xl[i + 1] - xl[i]) / (ul[i + 1] - ul[i])
    run["reattachment_x_m"] = round(float(xr), 4)
    print(f"{run['case']}: reattachment at x = {xr:.4f} m = {xr / STEP_HEIGHT:.2f} step heights")
(ft.RUNS / "summary.json").write_text(json.dumps(summary, indent=2))
