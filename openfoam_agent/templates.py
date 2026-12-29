"""Case templates: which tutorial to start from, what the agent may change, and
the monitors that the automatic checks read.

Each template is an OpenFOAM v2406 tutorial (or, for the sphere and the heated cavity, a case
written here by `build`, since the tutorials do not have them) plus a few changes made when the
case is created (see `setup`):
- function objects in system/monitors, written at every iteration/time step,
  so that convergence of the key quantities can be checked afterwards;
- pitzDaily: the inlet k, epsilon and omega are computed from the inlet
  velocity (turbulence intensity 5 %, mixing length 2.54 mm). At 10 m/s this
  gives exactly the tutorial values; at other velocities the inlet turbulence
  stays physically consistent instead of keeping the 10 m/s values.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import foamdict as fd
from .errors import FoamAgentError

CMU = 0.09


@dataclass(frozen=True)
class Parameter:
    name: str
    unit: str
    description: str
    default: Any
    kind: type = float
    choices: tuple | None = None
    min: float | None = None
    max: float | None = None

    def validate(self, value):
        if self.choices is not None:
            if value not in self.choices:
                raise FoamAgentError(f"{self.name} must be one of {list(self.choices)}, got {value!r}")
            return value
        try:
            v = self.kind(value)
        except (TypeError, ValueError):
            raise FoamAgentError(f"{self.name} must be a number ({self.unit}), got {value!r}") from None
        if self.kind is int and float(value) != int(v):
            raise FoamAgentError(f"{self.name} must be an integer, got {value!r}")
        if (self.min is not None and v < self.min) or (self.max is not None and v > self.max):
            raise FoamAgentError(f"{self.name} = {v} is outside the allowed range "
                                 f"[{self.min}, {self.max}] {self.unit}")
        return v

    def describe(self) -> dict:
        d = {"unit": self.unit, "description": self.description, "default": self.default}
        if self.choices:
            d["choices"] = list(self.choices)
        if self.min is not None or self.max is not None:
            d["range"] = [self.min, self.max]
        return d


@dataclass
class Template:
    name: str
    tutorial: str | None
    solver: str
    description: str
    physics: str
    equations: str
    validation: str
    parameters: dict[str, Parameter]
    monitors: str
    setup: Callable[[Path], None]
    apply: Callable[[Path, str, Any], list[dict]]
    read: Callable[[Path], dict]
    derived: Callable[[dict], dict]
    preprocess: list[str] = field(default_factory=lambda: ["blockMesh"])
    #: physical settings of the tutorial that physics.py compares a case with:
    #: "gravity" (vector, m/s2), "inflow" ({"patch", "direction"}: the inlet velocity
    #: points into the domain along this direction) and "boundaries" ({file: {patch: role}}:
    #: the role of each boundary condition of the velocity and pressure, see physics.ROLES)
    reference: dict = field(default_factory=dict)
    #: writes the base case into a folder, for a template that is not a tutorial
    build: Callable[[Path], None] | None = None

    def describe(self) -> dict:
        return {"name": self.name, "solver": self.solver, "description": self.description,
                "physics": self.physics, "equations": self.equations,
                "validation_reference": self.validation, "tutorial": self.tutorial,
                "parameters": {k: p.describe() for k, p in self.parameters.items()}}


# --- helpers -------------------------------------------------------------------

def _read(case: Path, rel: str) -> str:
    path = case / rel
    if not path.exists():
        raise FoamAgentError(f"{rel} is missing in case '{case.name}'")
    return path.read_text()


def _set(case: Path, rel: str, entry: str, value: str) -> dict:
    """Set one entry and return the change (old -> new)."""
    text = _read(case, rel)
    old = fd.get(fd.parse(text), entry)
    try:
        new_text = fd.set_entry(text, entry, value)
    except KeyError as exc:
        raise FoamAgentError(f"cannot set {entry} in {rel}: {exc}") from None
    (case / rel).write_text(new_text)
    return {"file": rel, "entry": entry, "old": old if isinstance(old, str) else None, "new": value}


def _get(case: Path, rel: str, entry: str):
    try:
        return fd.get(fd.parse(_read(case, rel)), entry)
    except FoamAgentError:
        return None


def _monitor_include(case: Path) -> None:
    """Add `#include "monitors"` to the functions block of controlDict."""
    rel = "system/controlDict"
    text = _read(case, rel)
    if '#include "monitors"' in text:
        return
    d = fd.parse(text)
    funcs = d.get("functions")
    if isinstance(funcs, fd.FoamDict):
        line_start = text.rfind("\n", 0, funcs.close) + 1
        text = text[:line_start] + '    #include "monitors"\n' + text[line_start:]
    else:
        text = fd._insert(text, d, 'functions\n{\n    #include "monitors"\n}\n')
    (case / rel).write_text(text)


_HEADER = """/*--------------------------------*- C++ -*----------------------------------*\\
  Monitors added by openfoam_agent. They are written at every iteration or
  time step and read by the automatic checks (key quantities, mass balance).
\\*---------------------------------------------------------------------------*/
"""


def _surface(name: str, patch: str, operation: str, fld: str) -> str:
    return f"""{name}
{{
    type            surfaceFieldValue;
    libs            (fieldFunctionObjects);
    regionType      patch;
    name            {patch};
    operation       {operation};
    fields          ({fld});
    writeFields     false;
    log             false;
    writeControl    timeStep;
    writeInterval   1;
}}
"""


def _blocks(text: str) -> list[tuple[int, int, int]]:
    seg = text[text.index("blocks"):]
    seg = seg[:seg.index(");") + 2]
    return [tuple(int(x) for x in m) for m in
            re.findall(r"hex\s*\([\d\s]+\)\s*\((\d+)\s+(\d+)\s+(\d+)\)", seg)]


def _scale_blocks(case: Path, factor: float) -> dict:
    meta = load_meta(case)
    original = [tuple(b) for b in meta["original_blocks"]]
    rel = "system/blockMeshDict"
    text = _read(case, rel)
    start = text.index("blocks")
    end = text.index(");", start) + 2
    counts = iter(original)

    def repl(m):
        nx, ny, nz = next(counts)
        new = (max(1, round(nx * factor)), max(1, round(ny * factor)), nz)
        return f"{m.group(1)}({new[0]} {new[1]} {new[2]})"

    seg = re.sub(r"(hex\s*\([\d\s]+\)\s*)\(\d+\s+\d+\s+\d+\)", repl, text[start:end])
    (case / rel).write_text(text[:start] + seg + text[end:])
    meta["mesh_refinement"] = factor
    save_meta(case, meta)
    cells = sum(max(1, round(nx * factor)) * max(1, round(ny * factor)) * nz for nx, ny, nz in original)
    return {"file": rel, "entry": "blocks", "old": None,
            "new": f"cell counts x{factor:g} ({cells} cells)"}


def _square_mesh(case: Path, n: int) -> dict:
    """n x n cells in the single block of a square 2D cavity."""
    rel = "system/blockMeshDict"
    text = _read(case, rel)
    new = re.sub(r"(hex\s*\([\d\s]+\)\s*)\(\d+\s+\d+\s+(\d+)\)", rf"\g<1>({n} {n} \g<2>)", text)
    (case / rel).write_text(new)
    return {"file": rel, "entry": "blocks", "old": None, "new": f"({n} {n} 1) = {n * n} cells"}


def load_meta(case: Path) -> dict:
    path = case / "case.json"
    return json.loads(path.read_text()) if path.exists() else {}


def save_meta(case: Path, meta: dict) -> None:
    (case / "case.json").write_text(json.dumps(meta, indent=2))


# --- pitzDaily -----------------------------------------------------------------

STEP_HEIGHT = 0.0254  # m
PITZ_MODELS = ("kEpsilon", "realizableKE", "RNGkEpsilon", "kOmegaSST", "kOmega")


def _pitz_setup(case: Path) -> None:
    _set_dict = lambda rel, path, entries: (case / rel).write_text(  # noqa: E731
        fd.set_dict(_read(case, rel), path, entries))
    _set_dict("0/k", "boundaryField/inlet", {
        "type": "turbulentIntensityKineticEnergyInlet", "intensity": "0.05",
        "value": "uniform 0.375"})
    _set_dict("0/epsilon", "boundaryField/inlet", {
        "type": "turbulentMixingLengthDissipationRateInlet", "mixingLength": "0.00254",
        "value": "uniform 14.855"})
    _set_dict("0/omega", "boundaryField/inlet", {
        "type": "turbulentMixingLengthFrequencyInlet", "mixingLength": "0.00254",
        "value": "uniform 440.15"})
    (case / "system/monitors").write_text(
        _HEADER + _surface("pressureInlet", "inlet", "areaAverage", "p")
        + _surface("pressureOutlet", "outlet", "areaAverage", "p")
        + _surface("flowRateInlet", "inlet", "sum", "phi")
        + _surface("flowRateOutlet", "outlet", "sum", "phi"))
    _monitor_include(case)


def _pitz_apply(case: Path, name: str, value) -> list[dict]:
    if name == "inlet_velocity":
        return [_set(case, "0/U", "boundaryField/inlet/value", f"uniform ({value:g} 0 0)")]
    if name == "turbulence_model":
        return [_set(case, "constant/turbulenceProperties", "simulationType", "RAS"),
                _set(case, "constant/turbulenceProperties", "RAS/RASModel", value)]
    if name == "nu":
        return [_set(case, "constant/transportProperties", "nu", f"{value:g}")]
    if name == "max_iterations":
        return [_set(case, "system/controlDict", "endTime", str(int(value)))]
    if name == "mesh_refinement":
        return [_scale_blocks(case, value)]
    if name == "inlet_turbulence_intensity":
        return [_set(case, "0/k", "boundaryField/inlet/intensity", f"{value:g}")]
    if name == "inlet_mixing_length":
        return [_set(case, "0/epsilon", "boundaryField/inlet/mixingLength", f"{value:g}"),
                _set(case, "0/omega", "boundaryField/inlet/mixingLength", f"{value:g}")]
    if name == "residual_tolerance":
        rel = "system/fvSolution"
        return [_set(case, rel, "SIMPLE/residualControl/p", f"{10 * value:g}"),
                _set(case, rel, "SIMPLE/residualControl/U", f"{value:g}"),
                _set(case, rel, "SIMPLE/residualControl/(k|epsilon|omega|f|v2)", f"{value:g}")]
    if name == "relaxation_factor":
        rel = "system/fvSolution"
        return [_set(case, rel, "relaxationFactors/equations/U", f"{value:g}"),
                _set(case, rel, "relaxationFactors/equations/.*", f"{value:g}")]
    raise FoamAgentError(f"unknown parameter {name}")


def _pitz_read(case: Path) -> dict:
    u = fd.parse_uniform(_get(case, "0/U", "boundaryField/inlet/value"))
    return {
        "inlet_velocity": u[0] if isinstance(u, list) else None,
        "turbulence_model": _get(case, "constant/turbulenceProperties", "RAS/RASModel")
        if _get(case, "constant/turbulenceProperties", "simulationType") == "RAS" else
        _get(case, "constant/turbulenceProperties", "simulationType"),
        "nu": fd.to_float(_get(case, "constant/transportProperties", "nu")),
        "max_iterations": fd.to_float(_get(case, "system/controlDict", "endTime")),
        "mesh_refinement": load_meta(case).get("mesh_refinement", 1.0),
        "inlet_turbulence_intensity": fd.to_float(_get(case, "0/k", "boundaryField/inlet/intensity")),
        "inlet_mixing_length": fd.to_float(_get(case, "0/epsilon", "boundaryField/inlet/mixingLength")),
        "residual_tolerance": fd.to_float(_get(case, "system/fvSolution", "SIMPLE/residualControl/U")),
        "relaxation_factor": fd.to_float(_get(case, "system/fvSolution", "relaxationFactors/equations/U")),
    }


def _pitz_derived(p: dict) -> dict:
    out = {}
    u, nu = p.get("inlet_velocity"), p.get("nu")
    if u and nu:
        out["reynolds_number_step_height"] = round(u * STEP_HEIGHT / nu)
    i, length = p.get("inlet_turbulence_intensity"), p.get("inlet_mixing_length")
    if u and i and length:
        k = 1.5 * (i * u) ** 2
        out["inlet_k"] = round(k, 6)
        out["inlet_epsilon"] = round(CMU ** 0.75 * k ** 1.5 / length, 4)
        out["inlet_omega"] = round(math.sqrt(k) / (CMU ** 0.25 * length), 3)
    return out


PITZ = Template(
    name="pitzDaily",
    tutorial="incompressible/simpleFoam/pitzDaily",
    solver="simpleFoam",
    description="2D backward-facing step (Pitz & Daily 1983): channel of height 25.4 mm "
                "after a 25.4 mm step, then a contraction. Patches: inlet, outlet, upperWall, "
                "lowerWall, frontAndBack.",
    physics="steady, incompressible, turbulent (RANS)",
    equations="continuity + Reynolds-averaged momentum (SIMPLE) + 2-equation turbulence model",
    validation="Pitz & Daily (1983), AIAA J. 21(11): reattachment length of the "
               "non-reacting backward-facing step flow",
    parameters={
        "inlet_velocity": Parameter("inlet_velocity", "m/s", "uniform inlet velocity (x direction)",
                                    10.0, float, min=0.1, max=100),
        "turbulence_model": Parameter("turbulence_model", "-", "RAS turbulence model",
                                      "kEpsilon", str, choices=PITZ_MODELS),
        "nu": Parameter("nu", "m2/s", "kinematic viscosity", 1e-5, float, min=1e-7, max=1e-2),
        "max_iterations": Parameter("max_iterations", "-", "maximum SIMPLE iterations (endTime)",
                                    2000, int, min=10, max=100000),
        "mesh_refinement": Parameter("mesh_refinement", "-", "factor on the number of cells in "
                                     "each direction (1 = 12225 cells)", 1.0, float, min=0.25, max=4),
        "inlet_turbulence_intensity": Parameter("inlet_turbulence_intensity", "-",
                                                "inlet turbulence intensity", 0.05, float,
                                                min=0.001, max=0.5),
        "inlet_mixing_length": Parameter("inlet_mixing_length", "m", "inlet turbulent mixing "
                                         "length", 0.00254, float, min=1e-5, max=0.1),
        "residual_tolerance": Parameter("residual_tolerance", "-", "SIMPLE stops when the initial "
                                        "residuals of U, k, epsilon/omega fall below this value "
                                        "(p: 10 times this value)", 1e-3, float, min=1e-8, max=1e-1),
        "relaxation_factor": Parameter("relaxation_factor", "-", "under-relaxation factor of all "
                                       "equations (SIMPLEC); lower it (e.g. 0.7) when the iterations "
                                       "oscillate", 0.9, float, min=0.1, max=1.0),
    },
    monitors="pressureInlet, pressureOutlet (areaAverage p), flowRateInlet, flowRateOutlet (sum phi)",
    setup=_pitz_setup, apply=_pitz_apply, read=_pitz_read, derived=_pitz_derived,
    reference={"inflow": {"patch": "inlet", "direction": (1.0, 0.0, 0.0)},
               "boundaries": {
                   "0/U": {"inlet": "imposed", "outlet": "outflow", "upperWall": "wall",
                           "lowerWall": "wall"},
                   "0/p": {"inlet": "gradient", "outlet": "fixed", "upperWall": "gradient",
                           "lowerWall": "gradient"}}},
)


# --- cavity ----------------------------------------------------------------------

CAVITY_SIZE = 0.1  # m


def _cavity_setup(case: Path) -> None:
    (case / "system/monitors").write_text(_HEADER + """probes
{
    type            probes;
    libs            (sampling);
    writeControl    timeStep;
    writeInterval   1;
    fields          (U p);
    probeLocations
    (
        (0.05 0.05 0.005)
        (0.05 0.09 0.005)
        (0.09 0.05 0.005)
    );
}
""")
    _monitor_include(case)


def _cavity_apply(case: Path, name: str, value) -> list[dict]:
    if name == "lid_velocity":
        return [_set(case, "0/U", "boundaryField/movingWall/value", f"uniform ({value:g} 0 0)")]
    if name == "nu":
        return [_set(case, "constant/transportProperties", "nu", f"{value:g}")]
    if name == "end_time":
        return [_set(case, "system/controlDict", "endTime", f"{value:g}")]
    if name == "delta_t":
        return [_set(case, "system/controlDict", "deltaT", f"{value:g}")]
    if name == "write_interval":
        return [_set(case, "system/controlDict", "writeInterval", str(int(value)))]
    if name == "mesh_cells":
        return [_square_mesh(case, int(value))]
    raise FoamAgentError(f"unknown parameter {name}")


def _cavity_read(case: Path) -> dict:
    u = fd.parse_uniform(_get(case, "0/U", "boundaryField/movingWall/value"))
    text = (case / "system/blockMeshDict").read_text() if (case / "system/blockMeshDict").exists() else ""
    blocks = _blocks(text) if "blocks" in text else []
    return {
        "lid_velocity": u[0] if isinstance(u, list) else None,
        "nu": fd.to_float(_get(case, "constant/transportProperties", "nu")),
        "end_time": fd.to_float(_get(case, "system/controlDict", "endTime")),
        "delta_t": fd.to_float(_get(case, "system/controlDict", "deltaT")),
        "write_interval": fd.to_float(_get(case, "system/controlDict", "writeInterval")),
        "mesh_cells": blocks[0][0] if blocks else None,
    }


def _cavity_derived(p: dict) -> dict:
    out = {}
    u, nu, dt, n = p.get("lid_velocity"), p.get("nu"), p.get("delta_t"), p.get("mesh_cells")
    if u and nu:
        out["reynolds_number"] = round(u * CAVITY_SIZE / nu, 3)
    if u and dt and n:
        co = u * dt / (CAVITY_SIZE / n)
        out["estimated_max_courant"] = round(co, 3)
        if co > 1:
            out["warning"] = (f"estimated Courant number {co:.2f} > 1: icoFoam will likely "
                              f"diverge; use delta_t <= {CAVITY_SIZE / n / u:.3g} s")
    return out


CAVITY = Template(
    name="cavity",
    tutorial="incompressible/icoFoam/cavity/cavity",
    solver="icoFoam",
    description="2D lid-driven square cavity (0.1 m x 0.1 m), lid moving in x. "
                "Patches: movingWall, fixedWalls, frontAndBack.",
    physics="transient, incompressible, laminar",
    equations="continuity + unsteady Navier-Stokes (PISO), no turbulence model",
    validation="Ghia, Ghia & Shin (1982), J. Comput. Phys. 48: centreline velocities at Re = 100",
    parameters={
        "lid_velocity": Parameter("lid_velocity", "m/s", "lid velocity (x direction)", 1.0, float,
                                  min=1e-3, max=100),
        "nu": Parameter("nu", "m2/s", "kinematic viscosity", 0.01, float, min=1e-6, max=1),
        "end_time": Parameter("end_time", "s", "end time", 0.5, float, min=1e-3, max=1000),
        "delta_t": Parameter("delta_t", "s", "time step", 0.005, float, min=1e-6, max=1),
        "write_interval": Parameter("write_interval", "time steps", "write results every N steps",
                                    20, int, min=1, max=100000),
        "mesh_cells": Parameter("mesh_cells", "-", "cells in each direction", 20, int, min=4, max=400),
    },
    monitors="probes of U and p at (0.05 0.05), (0.05 0.09), (0.09 0.05)",
    setup=_cavity_setup, apply=_cavity_apply, read=_cavity_read, derived=_cavity_derived,
    reference={"boundaries": {"0/U": {"movingWall": "imposed", "fixedWalls": "wall"},
                              "0/p": {"movingWall": "gradient", "fixedWalls": "gradient"}}},
)


# --- damBreak --------------------------------------------------------------------

def _dambreak_setup(case: Path) -> None:
    orig = case / "0.orig"
    if orig.is_dir() and not (case / "0").exists():
        import shutil
        shutil.copytree(orig, case / "0")
    (case / "system/monitors").write_text(_HEADER + """waterVolume
{
    type            volFieldValue;
    libs            (fieldFunctionObjects);
    regionType      all;
    operation       volIntegrate;
    fields          (alpha.water);
    writeFields     false;
    log             false;
    writeControl    timeStep;
    writeInterval   1;
}
waterOutflow
{
    type            surfaceFieldValue;
    libs            (fieldFunctionObjects);
    regionType      patch;
    name            atmosphere;
    operation       sum;
    fields          (alphaPhi0.water);
    writeFields     false;
    log             false;
    writeControl    timeStep;
    writeInterval   1;
}
""")
    _monitor_include(case)


def _dambreak_apply(case: Path, name: str, value) -> list[dict]:
    if name == "end_time":
        return [_set(case, "system/controlDict", "endTime", f"{value:g}")]
    if name == "max_courant":
        return [_set(case, "system/controlDict", "maxCo", f"{value:g}"),
                _set(case, "system/controlDict", "maxAlphaCo", f"{value:g}")]
    if name == "mesh_refinement":
        return [_scale_blocks(case, value)]
    raise FoamAgentError(f"unknown parameter {name}")


def _dambreak_read(case: Path) -> dict:
    return {
        "end_time": fd.to_float(_get(case, "system/controlDict", "endTime")),
        "max_courant": fd.to_float(_get(case, "system/controlDict", "maxCo")),
        "mesh_refinement": load_meta(case).get("mesh_refinement", 1.0),
    }


DAMBREAK = Template(
    name="damBreak",
    tutorial="multiphase/interFoam/laminar/damBreak/damBreak",
    solver="interFoam",
    description="2D dam break: a water column collapses and hits an obstacle (0.584 m x 0.584 m "
                "tank). Patches: leftWall, rightWall, lowerWall, atmosphere, defaultFaces.",
    physics="transient, incompressible, two-phase (water/air), laminar",
    equations="continuity + Navier-Stokes with variable density + VOF transport of alpha.water "
              "(PIMPLE, adaptive time step)",
    validation="Martin & Moyce (1952): water front position (qualitative here)",
    parameters={
        "end_time": Parameter("end_time", "s", "end time", 1.0, float, min=0.01, max=10),
        "max_courant": Parameter("max_courant", "-", "maximum Courant number (adaptive time step)",
                                 1.0, float, min=0.05, max=5),
        "mesh_refinement": Parameter("mesh_refinement", "-", "factor on the number of cells in "
                                     "each direction", 1.0, float, min=0.5, max=4),
    },
    monitors="waterVolume (volume integral of alpha.water)",
    setup=_dambreak_setup, apply=_dambreak_apply, read=_dambreak_read,
    derived=lambda p: {}, preprocess=["blockMesh", "setFields"],
    reference={"gravity": (0.0, -9.81, 0.0),
               "boundaries": {
                   "0/U": {"leftWall": "wall", "rightWall": "wall", "lowerWall": "wall",
                           "atmosphere": "outflow"},
                   "0/p_rgh": {"leftWall": "gradient", "rightWall": "gradient",
                               "lowerWall": "gradient", "atmosphere": "fixed"}}},
)


# --- sphere ----------------------------------------------------------------------

SPHERE_DIAMETER = 1.0  # m
SPHERE_AREA = math.pi * SPHERE_DIAMETER ** 2 / 4  # frontal area, m2
_FOAM = "FoamFile {{ version 2.0; format ascii; class {cls}; object {obj}; }}\n"


def _sphere_snappy(level: int) -> str:
    return _FOAM.format(cls="dictionary", obj="snappyHexMeshDict") + f"""
castellatedMesh true;
snap            true;
addLayers       true;

geometry
{{
    sphere      {{ type searchableSphere; centre (0 0 0); radius {SPHERE_DIAMETER / 2:g}; }}
    nearSphere  {{ type searchableSphere; centre (0 0 0); radius {SPHERE_DIAMETER:g}; }}
    wake        {{ type searchableBox; min (0 -0.8 -0.8); max (3 0.8 0.8); }}
}}

castellatedMeshControls
{{
    maxLocalCells       4000000;
    maxGlobalCells      8000000;
    minRefinementCells  10;
    maxLoadUnbalance    0.1;
    nCellsBetweenLevels 3;
    features            ();
    refinementSurfaces
    {{
        sphere {{ level ({level} {level}); patchInfo {{ type wall; }} }}
    }}
    resolveFeatureAngle 30;
    refinementRegions
    {{
        nearSphere {{ mode inside; levels ((1e15 {max(level - 1, 0)})); }}
        wake       {{ mode inside; levels ((1e15 {max(level - 2, 0)})); }}
    }}
    locationInMesh (-3.013 0.0127 0.0171);
    allowFreeStandingZoneFaces true;
}}

snapControls
{{
    nSmoothPatch 3; tolerance 2.0; nSolveIter 50; nRelaxIter 5;
    nFeatureSnapIter 10; implicitFeatureSnap false; explicitFeatureSnap false;
}}

addLayersControls
{{
    relativeSizes true;
    layers {{ sphere {{ nSurfaceLayers 3; }} }}
    expansionRatio 1.2; finalLayerThickness 0.5; minThickness 0.1; nGrow 0;
    featureAngle 60; slipFeatureAngle 30; nRelaxIter 3; nSmoothSurfaceNormals 1;
    nSmoothNormals 3; nSmoothThickness 10; maxFaceThicknessRatio 0.5;
    maxThicknessToMedialRatio 0.3; minMedialAxisAngle 90; nBufferCellsNoExtrude 0;
    nLayerIter 50;
}}

meshQualityControls
{{
    #includeEtc "caseDicts/meshQualityDict"
    nSmoothScale 4;
    errorReduction 0.75;
}}

writeFlags ();
mergeTolerance 1e-6;
"""


def _sphere_build(dest: Path) -> None:
    """The base case: a sphere of diameter 1 m at the origin, in a 20 m x 10 m x 10 m box
    (5 m upstream, 15 m downstream); U = 1 m/s, nu = 0.01 m2/s (Re = 100)."""
    files = {
        "system/blockMeshDict": _FOAM.format(cls="dictionary", obj="blockMeshDict") + """
scale 1;
// background mesh of snappyHexMesh: cells of 0.5 m (half a diameter)
vertices ( (-5 -5 -5) (15 -5 -5) (15 5 -5) (-5 5 -5) (-5 -5 5) (15 -5 5) (15 5 5) (-5 5 5) );
blocks ( hex (0 1 2 3 4 5 6 7) (40 20 20) simpleGrading (1 1 1) );
edges ();
boundary
(
    inlet  { type patch; faces ((0 4 7 3)); }
    outlet { type patch; faces ((1 2 6 5)); }
    sides  { type symmetry; faces ((0 1 5 4) (3 7 6 2) (0 3 2 1) (4 5 6 7)); }
);
""",
        "system/snappyHexMeshDict": _sphere_snappy(4),
        "system/controlDict": _FOAM.format(cls="dictionary", obj="controlDict") + """
application     simpleFoam;
startFrom       startTime;
startTime       0;
stopAt          endTime;
endTime         2000;
deltaT          1;
writeControl    timeStep;
writeInterval   2000;
purgeWrite      0;
writeFormat     ascii;
writePrecision  8;
writeCompression off;
timeFormat      general;
timePrecision   6;
runTimeModifiable true;
""",
        "system/fvSchemes": _FOAM.format(cls="dictionary", obj="fvSchemes") + """
ddtSchemes      { default steadyState; }
gradSchemes     { default Gauss linear; grad(U) cellLimited Gauss linear 1; }
divSchemes
{
    default         none;
    div(phi,U)      bounded Gauss linearUpwind grad(U);
    div((nuEff*dev2(T(grad(U))))) Gauss linear;
}
laplacianSchemes { default Gauss linear limited corrected 0.33; }
interpolationSchemes { default linear; }
snGradSchemes   { default limited corrected 0.33; }
wallDist        { method meshWave; }
""",
        "system/fvSolution": _FOAM.format(cls="dictionary", obj="fvSolution") + """
solvers
{
    p { solver GAMG; smoother GaussSeidel; tolerance 1e-7; relTol 0.05; }
    U { solver smoothSolver; smoother symGaussSeidel; tolerance 1e-8; relTol 0.1; }
}
SIMPLE
{
    nNonOrthogonalCorrectors 1;
    consistent      yes;
    residualControl { p 1e-05; U 1e-06; }
}
relaxationFactors { equations { U 0.9; } }
""",
        "constant/transportProperties": _FOAM.format(cls="dictionary", obj="transportProperties")
        + "\ntransportModel  Newtonian;\nnu              0.01;\n",
        "constant/turbulenceProperties": _FOAM.format(cls="dictionary", obj="turbulenceProperties")
        + "\nsimulationType  laminar;\n",
        "0/U": _FOAM.format(cls="volVectorField", obj="U") + """
dimensions      [0 1 -1 0 0 0 0];
internalField   uniform (1 0 0);
boundaryField
{
    inlet  { type fixedValue; value uniform (1 0 0); }
    outlet { type inletOutlet; inletValue uniform (0 0 0); value uniform (1 0 0); }
    sides  { type symmetry; }
    sphere { type noSlip; }
}
""",
        "0/p": _FOAM.format(cls="volScalarField", obj="p") + """
dimensions      [0 2 -2 0 0 0 0];
internalField   uniform 0;
boundaryField
{
    inlet  { type zeroGradient; }
    outlet { type fixedValue; value uniform 0; }
    sides  { type symmetry; }
    sphere { type zeroGradient; }
}
""",
    }
    for rel, text in files.items():
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        (dest / rel).write_text(text)


def _sphere_force_coeffs(u: float) -> str:
    return f"""forceCoeffs
{{
    type            forceCoeffs;
    libs            (forces);
    patches         (sphere);
    rho             rhoInf;
    rhoInf          1;
    CofR            (0 0 0);
    liftDir         (0 1 0);
    dragDir         (1 0 0);
    pitchAxis       (0 0 1);
    magUInf         {u:g};
    lRef            {SPHERE_DIAMETER:g};
    Aref            {SPHERE_AREA:.9g};
    log             false;
    writeControl    timeStep;
    writeInterval   1;
}}
"""


def _sphere_setup(case: Path) -> None:
    (case / "system/monitors").write_text(
        _HEADER + _sphere_force_coeffs(1.0)
        + _surface("flowRateInlet", "inlet", "sum", "phi")
        + _surface("flowRateOutlet", "outlet", "sum", "phi"))
    _monitor_include(case)


def _sphere_apply(case: Path, name: str, value) -> list[dict]:
    if name == "inlet_velocity":
        u = f"uniform ({value:g} 0 0)"
        return [_set(case, "0/U", "boundaryField/inlet/value", u),
                _set(case, "0/U", "boundaryField/outlet/value", u),
                _set(case, "0/U", "internalField", u),
                _set(case, "system/monitors", "forceCoeffs/magUInf", f"{value:g}")]
    if name == "nu":
        return [_set(case, "constant/transportProperties", "nu", f"{value:g}")]
    if name == "surface_level":
        rel, lv = "system/snappyHexMeshDict", int(value)
        base = "castellatedMeshControls/refinement"
        return [_set(case, rel, f"{base}Surfaces/sphere/level", f"({lv} {lv})"),
                _set(case, rel, f"{base}Regions/nearSphere/levels", f"((1e15 {max(lv - 1, 0)}))"),
                _set(case, rel, f"{base}Regions/wake/levels", f"((1e15 {max(lv - 2, 0)}))")]
    if name == "max_iterations":
        return [_set(case, "system/controlDict", "endTime", str(int(value))),
                _set(case, "system/controlDict", "writeInterval", str(int(value)))]
    if name == "residual_tolerance":
        rel = "system/fvSolution"
        return [_set(case, rel, "SIMPLE/residualControl/p", f"{10 * value:g}"),
                _set(case, rel, "SIMPLE/residualControl/U", f"{value:g}")]
    if name == "relaxation_factor":
        return [_set(case, "system/fvSolution", "relaxationFactors/equations/U", f"{value:g}")]
    raise FoamAgentError(f"unknown parameter {name}")


def _sphere_read(case: Path) -> dict:
    u = fd.parse_uniform(_get(case, "0/U", "boundaryField/inlet/value"))
    level = _get(case, "system/snappyHexMeshDict",
                 "castellatedMeshControls/refinementSurfaces/sphere/level")
    m = re.match(r"\(\s*(\d+)", level) if isinstance(level, str) else None
    return {
        "inlet_velocity": u[0] if isinstance(u, list) else None,
        "nu": fd.to_float(_get(case, "constant/transportProperties", "nu")),
        "surface_level": int(m.group(1)) if m else None,
        "max_iterations": fd.to_float(_get(case, "system/controlDict", "endTime")),
        "residual_tolerance": fd.to_float(_get(case, "system/fvSolution", "SIMPLE/residualControl/U")),
        "relaxation_factor": fd.to_float(_get(case, "system/fvSolution", "relaxationFactors/equations/U")),
    }


def _sphere_derived(p: dict) -> dict:
    out = {}
    u, nu, level = p.get("inlet_velocity"), p.get("nu"), p.get("surface_level")
    if u and nu:
        out["reynolds_number"] = round(u * SPHERE_DIAMETER / nu, 3)
    if level is not None:
        out["surface_cell_size_m"] = SPHERE_DIAMETER / 2 ** (level + 1)
    return out


SPHERE = Template(
    name="sphere",
    tutorial=None,
    solver="simpleFoam",
    description="3D sphere of diameter 1 m at the origin, in a uniform stream along x: box from "
                "x = -5 m to 15 m, y and z from -5 m to 5 m. The mesh is made by snappyHexMesh "
                "from a background blockMesh (cells of 0.5 m), refined at the sphere and in its "
                "wake, with 3 cell layers on the sphere. Patches: inlet, outlet, sides "
                "(symmetry), sphere (wall). The forceCoeffs monitor writes the drag coefficient "
                "Cd (reference area: the frontal area pi D^2 / 4).",
    physics="steady, incompressible, laminar, 3D",
    equations="continuity + steady Navier-Stokes (SIMPLEC), no turbulence model",
    validation="Clift, Grace & Weber (1978), Bubbles, Drops and Particles: standard drag curve "
               "of a sphere; Taneda (1956): length of the steady wake",
    parameters={
        "inlet_velocity": Parameter("inlet_velocity", "m/s", "uniform inlet velocity (x direction)",
                                    1.0, float, min=1e-3, max=100),
        "nu": Parameter("nu", "m2/s", "kinematic viscosity", 0.01, float, min=1e-7, max=10),
        "surface_level": Parameter("surface_level", "-", "snappyHexMesh refinement level at the "
                                   "sphere: cells of D / 2^(level+1) at its surface (3: about "
                                   "26 000 cells, 4: 59 000, 5: 250 000)", 4, int, min=1, max=6),
        "max_iterations": Parameter("max_iterations", "-", "maximum SIMPLE iterations (endTime)",
                                    2000, int, min=10, max=100000),
        "residual_tolerance": Parameter("residual_tolerance", "-", "SIMPLE stops when the initial "
                                        "residual of U falls below this value (p: 10 times this "
                                        "value)", 1e-6, float, min=1e-9, max=1e-1),
        "relaxation_factor": Parameter("relaxation_factor", "-", "under-relaxation factor of U "
                                       "(SIMPLEC)", 0.9, float, min=0.1, max=1.0),
    },
    monitors="forceCoeffs (drag coefficient Cd of the sphere), flowRateInlet, flowRateOutlet "
             "(sum phi)",
    setup=_sphere_setup, apply=_sphere_apply, read=_sphere_read, derived=_sphere_derived,
    preprocess=["blockMesh", "snappyHexMesh -overwrite"],
    reference={"inflow": {"patch": "inlet", "direction": (1.0, 0.0, 0.0)},
               "boundaries": {
                   "0/U": {"inlet": "imposed", "outlet": "outflow", "sides": "slip",
                           "sphere": "wall"},
                   "0/p": {"inlet": "gradient", "outlet": "fixed", "sides": "gradient",
                           "sphere": "gradient"}}},
    build=_sphere_build,
)


# --- heated cavity ---------------------------------------------------------------

HEATED_SIZE = 0.1          # m, side of the square box
HEATED_T0 = 300.0          # K, mean temperature of the two walls
HEATED_BETA = 1 / 300      # 1/K, thermal expansion of a gas at 300 K (1 / T)
HEATED_PR = 0.71           # Prandtl number of air
GRAVITY = 9.81             # m/s2


def rayleigh_number(temperature_difference: float, nu: float) -> float:
    """Ra = g beta dT L^3 / (nu a), with the thermal diffusivity a = nu / Pr."""
    return (GRAVITY * HEATED_BETA * temperature_difference * HEATED_SIZE ** 3
            * HEATED_PR / nu ** 2)


def _heated_build(dest: Path) -> None:
    """The base case: a closed square box of 0.1 m filled with air, hot on the left, cold on the
    right, insulated above and below; 1 K between the walls (Ra = 1e5)."""
    def on_walls(condition: str) -> str:
        return "".join(f"    {p:14s} {{ {condition} }}\n"
                       for p in ("hotWall", "coldWall", "insulatedWalls"))
    empty = "    frontAndBack   { type empty; }\n"
    files = {
        "system/blockMeshDict": _FOAM.format(cls="dictionary", obj="blockMeshDict") + f"""
scale {HEATED_SIZE:g};
vertices ( (0 0 0) (1 0 0) (1 1 0) (0 1 0) (0 0 0.1) (1 0 0.1) (1 1 0.1) (0 1 0.1) );
blocks ( hex (0 1 2 3 4 5 6 7) (80 80 1) simpleGrading (1 1 1) );
edges ();
boundary
(
    hotWall        {{ type wall; faces ((0 4 7 3)); }}
    coldWall       {{ type wall; faces ((1 2 6 5)); }}
    insulatedWalls {{ type wall; faces ((0 1 5 4) (3 7 6 2)); }}
    frontAndBack   {{ type empty; faces ((0 3 2 1) (4 5 6 7)); }}
);
""",
        "system/controlDict": _FOAM.format(cls="dictionary", obj="controlDict") + """
application     buoyantBoussinesqSimpleFoam;
startFrom       startTime;
startTime       0;
stopAt          endTime;
endTime         10000;
deltaT          1;
writeControl    timeStep;
writeInterval   10000;
purgeWrite      0;
writeFormat     ascii;
writePrecision  10;
writeCompression off;
timeFormat      general;
timePrecision   6;
runTimeModifiable true;
""",
        "system/fvSchemes": _FOAM.format(cls="dictionary", obj="fvSchemes") + """
ddtSchemes      { default steadyState; }
gradSchemes     { default Gauss linear; }
divSchemes
{
    default         none;
    div(phi,U)      bounded Gauss linear;
    div(phi,T)      bounded Gauss linear;
    div((nuEff*dev2(T(grad(U))))) Gauss linear;
}
laplacianSchemes { default Gauss linear corrected; }
interpolationSchemes { default linear; }
snGradSchemes   { default corrected; }
""",
        "system/fvSolution": _FOAM.format(cls="dictionary", obj="fvSolution") + """
solvers
{
    p_rgh   { solver GAMG; smoother GaussSeidel; tolerance 1e-12; relTol 0.05; }
    "(U|T)" { solver PBiCGStab; preconditioner DILU; tolerance 1e-14; relTol 0.1; }
}
SIMPLE
{
    nNonOrthogonalCorrectors 0;
    pRefCell        0;
    pRefValue       0;
    residualControl { p_rgh 1e-06; U 1e-06; T 1e-06; }
}
relaxationFactors
{
    fields    { p_rgh 0.3; }
    equations { U 0.7; T 0.95; }
}
""",
        "constant/transportProperties": _FOAM.format(cls="dictionary", obj="transportProperties")
        + f"""
transportModel  Newtonian;
nu              1.5237e-05;     // air at about 295 K; 1 K between the walls gives Ra = 1e5
beta            {HEATED_BETA:.8g};
TRef            {HEATED_T0:g};
Pr              {HEATED_PR:g};
Prt             0.85;           // read by the solver, not used by a laminar flow
""",
        "constant/turbulenceProperties": _FOAM.format(cls="dictionary", obj="turbulenceProperties")
        + "\nsimulationType  laminar;\n",
        "constant/g": _FOAM.format(cls="uniformDimensionedVectorField", obj="g")
        + f"\ndimensions      [0 1 -2 0 0 0 0];\nvalue           (0 -{GRAVITY:g} 0);\n",
        "0/U": _FOAM.format(cls="volVectorField", obj="U") + f"""
dimensions      [0 1 -1 0 0 0 0];
internalField   uniform (0 0 0);
boundaryField
{{
{on_walls("type noSlip;")}{empty}}}
""",
        "0/T": _FOAM.format(cls="volScalarField", obj="T") + f"""
dimensions      [0 0 0 1 0 0 0];
internalField   uniform {HEATED_T0:g};
boundaryField
{{
    hotWall        {{ type fixedValue; value uniform {HEATED_T0 + 0.5:g}; }}
    coldWall       {{ type fixedValue; value uniform {HEATED_T0 - 0.5:g}; }}
    insulatedWalls {{ type zeroGradient; }}
    frontAndBack   {{ type empty; }}
}}
""",
        "0/p_rgh": _FOAM.format(cls="volScalarField", obj="p_rgh") + f"""
dimensions      [0 2 -2 0 0 0 0];
internalField   uniform 0;
boundaryField
{{
{on_walls("type fixedFluxPressure; rho rhok; value uniform 0;")}{empty}}}
""",
        "0/p": _FOAM.format(cls="volScalarField", obj="p") + f"""
dimensions      [0 2 -2 0 0 0 0];
internalField   uniform 0;
boundaryField
{{
{on_walls("type calculated; value uniform 0;")}{empty}}}
""",
        "0/alphat": _FOAM.format(cls="volScalarField", obj="alphat") + f"""
dimensions      [0 2 -1 0 0 0 0];
internalField   uniform 0;
boundaryField
{{
{on_walls("type calculated; value uniform 0;")}{empty}}}
""",
    }
    for rel, text in files.items():
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        (dest / rel).write_text(text)


def _heated_setup(case: Path) -> None:
    (case / "system/monitors").write_text(_HEADER + """gradT
{
    type            grad;
    libs            (fieldFunctionObjects);
    field           T;
    result          gradT;
    log             false;
    executeControl  timeStep;
    executeInterval 1;
    writeControl    none;
}
""" + _surface("hotWallGradT", "hotWall", "areaNormalAverage", "gradT")
        + _surface("coldWallGradT", "coldWall", "areaNormalAverage", "gradT"))
    _monitor_include(case)


def _heated_apply(case: Path, name: str, value) -> list[dict]:
    if name == "temperature_difference":
        return [_set(case, "0/T", f"boundaryField/{patch}/value",
                     f"uniform {HEATED_T0 + sign * value / 2:.10g}")
                for patch, sign in (("hotWall", 1), ("coldWall", -1))]
    if name == "nu":
        return [_set(case, "constant/transportProperties", "nu", f"{value:g}")]
    if name == "mesh_cells":
        return [_square_mesh(case, int(value))]
    if name == "max_iterations":
        return [_set(case, "system/controlDict", "endTime", str(int(value))),
                _set(case, "system/controlDict", "writeInterval", str(int(value)))]
    if name == "residual_tolerance":
        return [_set(case, "system/fvSolution", f"SIMPLE/residualControl/{f}", f"{value:g}")
                for f in ("p_rgh", "U", "T")]
    if name == "relaxation_factor":
        return [_set(case, "system/fvSolution", "relaxationFactors/equations/U", f"{value:g}"),
                _set(case, "system/fvSolution", "relaxationFactors/fields/p_rgh",
                     f"{1 - value:g}")]
    raise FoamAgentError(f"unknown parameter {name}")


def wall_temperature_difference(case: Path) -> float | None:
    """T(hotWall) - T(coldWall) in 0/T, or None if one of them is not a uniform value."""
    hot, cold = (fd.parse_uniform(_get(case, "0/T", f"boundaryField/{p}/value"))
                 for p in ("hotWall", "coldWall"))
    if isinstance(hot, float) and isinstance(cold, float):
        return round(hot - cold, 8)
    return None


def _heated_read(case: Path) -> dict:
    text = (case / "system/blockMeshDict").read_text() if (case / "system/blockMeshDict").exists() else ""
    blocks = _blocks(text) if "blocks" in text else []
    return {
        "temperature_difference": wall_temperature_difference(case),
        "nu": fd.to_float(_get(case, "constant/transportProperties", "nu")),
        "mesh_cells": blocks[0][0] if blocks else None,
        "max_iterations": fd.to_float(_get(case, "system/controlDict", "endTime")),
        "residual_tolerance": fd.to_float(_get(case, "system/fvSolution", "SIMPLE/residualControl/U")),
        "relaxation_factor": fd.to_float(_get(case, "system/fvSolution", "relaxationFactors/equations/U")),
    }


def _heated_derived(p: dict) -> dict:
    out = {}
    dt, nu = p.get("temperature_difference"), p.get("nu")
    if dt and nu:
        ra = rayleigh_number(dt, nu)
        out["rayleigh_number"] = float(f"{ra:.4g}")
        out["prandtl_number"] = HEATED_PR
        if ra > 1.5e6:
            out["warning"] = (f"Rayleigh number {ra:.2g}: this template was compared with published "
                              f"values up to 1e6. Above, use a finer mesh; above about 1e8 the flow "
                              f"is no longer steady")
    return out


HEATED = Template(
    name="heatedCavity",
    tutorial=None,
    solver="buoyantBoussinesqSimpleFoam",
    description="2D closed square box (0.1 m x 0.1 m) filled with air: the left wall is hot, the "
                "right wall is cold, the top and the bottom are insulated. The air rises along the "
                "hot wall and falls along the cold wall. The Rayleigh number is proportional to the "
                "temperature difference (1 K gives Ra = 1e5 with the default viscosity). Patches: "
                "hotWall, coldWall, insulatedWalls, frontAndBack. The monitors write the average "
                "temperature gradient on the two walls, which gives the Nusselt number (heat that "
                "crosses the box, divided by the heat that would cross still air).",
    physics="steady, laminar natural convection with heat transfer (Boussinesq approximation)",
    equations="continuity + steady Navier-Stokes with buoyancy + temperature equation (SIMPLE), "
              "no turbulence model",
    validation="de Vahl Davis (1983), Int. J. Numer. Methods Fluids 3: average Nusselt number "
               "1.118, 2.243, 4.519 and 8.800 at Ra = 1e3, 1e4, 1e5 and 1e6",
    parameters={
        "temperature_difference": Parameter("temperature_difference", "K", "temperature of the hot "
                                            "wall minus temperature of the cold wall (their mean "
                                            "stays at 300 K)", 1.0, float, min=1e-3, max=30),
        "nu": Parameter("nu", "m2/s", "kinematic viscosity (the Prandtl number stays at 0.71)",
                        1.5237e-5, float, min=1e-7, max=1e-2),
        "mesh_cells": Parameter("mesh_cells", "-", "cells in each direction", 80, int, min=10,
                                max=400),
        "max_iterations": Parameter("max_iterations", "-", "maximum SIMPLE iterations (endTime)",
                                    10000, int, min=10, max=100000),
        "residual_tolerance": Parameter("residual_tolerance", "-", "SIMPLE stops when the initial "
                                        "residuals of U, T and p_rgh fall below this value", 1e-6,
                                        float, min=1e-9, max=1e-1),
        "relaxation_factor": Parameter("relaxation_factor", "-", "under-relaxation factor of U; "
                                       "p_rgh gets 1 minus this value. Lower it (e.g. 0.5) when the "
                                       "iterations oscillate", 0.7, float, min=0.1, max=0.95),
    },
    monitors="hotWallGradT, coldWallGradT (area average of the normal temperature gradient)",
    setup=_heated_setup, apply=_heated_apply, read=_heated_read, derived=_heated_derived,
    reference={"gravity": (0.0, -9.81, 0.0),
               "boundaries": {
                   "0/U": {"hotWall": "wall", "coldWall": "wall", "insulatedWalls": "wall"},
                   "0/p_rgh": {"hotWall": "gradient", "coldWall": "gradient",
                               "insulatedWalls": "gradient"},
                   "0/T": {"hotWall": "held", "coldWall": "held",
                           "insulatedWalls": "insulated"}}},
    build=_heated_build,
)


TEMPLATES = {t.name: t for t in (PITZ, CAVITY, DAMBREAK, SPHERE, HEATED)}


def get_template(name: str) -> Template:
    if name not in TEMPLATES:
        raise FoamAgentError(f"unknown template '{name}'. Available: {sorted(TEMPLATES)}")
    return TEMPLATES[name]
