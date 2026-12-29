"""Physical plausibility: the settings that the convergence checks cannot judge.

A run can converge with the wrong physics. In the benchmark, a dam break whose gravity points
upwards passes every convergence check while 43 % of the water leaves the tank (task
L3-dambreak). These checks compare the physical settings of a case with those of the tutorial
its template comes from (`Template.reference` in templates.py). They need no run:
- gravity (constant/g): direction within DIRECTION_MAX_ANGLE_DEG of the template's, magnitude
  within GRAVITY_MAX_REL_DIFF of it;
- inflow: the fixed velocity of the inlet patch is not zero and points into the domain, within
  DIRECTION_MAX_ANGLE_DEG of the template's inflow direction;
- fluids (constant/transportProperties): positive viscosities and densities; in two-phase
  cases, the first phase (alpha = 1, the liquid) is denser than the second;
- boundary conditions of the velocity and the pressure (and of the temperature): each patch
  keeps the role it has in the template (ROLES: a no-slip wall stays a wall, the outlet keeps
  fixing the pressure level, a hot wall keeps its temperature...).
  Only the role is compared, not the type: noSlip and a fixedValue of (0 0 0) are both walls.

A warning stops nothing, since the user may want another set-up: the agent must say whether the
setting is intended. Only these settings are compared: for example, a wrong geometry, a wrong
value of a boundary condition other than the inflow, or a wrong turbulence boundary condition
is not detected here.
"""
from __future__ import annotations

import math
from pathlib import Path

from . import config
from . import foamdict as fd
from .errors import FoamSyntaxError
from .templates import TEMPLATES, load_meta


def _numbers(raw) -> list[float] | None:
    """'(0 -9.81 0)' -> [0.0, -9.81, 0.0]; a leading dimension set '[...]' is ignored."""
    if not isinstance(raw, str):
        return None
    text = raw.split("]")[-1].strip().strip("()")
    try:
        return [float(x) for x in text.split()]
    except ValueError:
        return None


def _scalar(raw) -> float | None:
    """'1e-05' or '[0 2 -1 0 0 0 0] 1e-05' -> 1e-05."""
    values = _numbers(raw)
    return values[-1] if values else None


def _fmt(v) -> str:
    return "(" + " ".join(f"{x:g}" for x in v) + ")"


def _angle_deg(a, b) -> float | None:
    na, nb = math.hypot(*a), math.hypot(*b)
    if na == 0 or nb == 0:
        return None
    cos = sum(x * y for x, y in zip(a, b)) / (na * nb)
    return math.degrees(math.acos(max(-1.0, min(1.0, cos))))


def check_gravity(g: list[float] | None, reference) -> list[str]:
    """Warnings for the gravity vector g of a case, compared with the template's."""
    fix = f"if this is not intended, set it back to {_fmt(reference)} (restore_from_template)"
    if g is None or len(g) != 3:
        return ["the gravity vector in constant/g cannot be read: " + fix]
    mag, ref_mag = math.hypot(*g), math.hypot(*reference)
    if mag == 0:
        return [f"gravity is zero in constant/g, while the template has {_fmt(reference)} m/s2: "
                + fix]
    out = []
    angle = _angle_deg(g, reference)
    if angle is not None and angle > config.DIRECTION_MAX_ANGLE_DEG:
        how = ": it points up instead of down" if angle > 135 else ""
        out.append(f"gravity in constant/g is {_fmt(g)} m/s2, {angle:.0f} degrees away from the "
                   f"template's {_fmt(reference)}{how}; " + fix)
    diff = abs(mag - ref_mag) / ref_mag
    if diff > config.GRAVITY_MAX_REL_DIFF:
        out.append(f"the magnitude of gravity in constant/g is {mag:.3g} m/s2, {100 * diff:.0f} % "
                   f"away from the template's {ref_mag:.3g} m/s2; " + fix)
    return out


def check_inflow(u: list[float], direction, patch: str) -> list[str]:
    """Warnings for the fixed velocity u of the inlet patch, compared with the template's
    inflow direction."""
    if math.hypot(*u) == 0:
        return [f"the velocity of patch '{patch}' is zero (0/U): no flow enters the domain"]
    angle = _angle_deg(u, direction)
    if angle is None or angle <= config.DIRECTION_MAX_ANGLE_DEG:
        return []
    how = ": it points out of the domain" if angle >= 90 else ""
    return [f"the velocity of patch '{patch}' is {_fmt(u)} m/s, {angle:.0f} degrees away from the "
            f"template's inflow direction {_fmt(direction)}{how}; if this is not intended, give "
            f"it the direction {_fmt(direction)} (set_boundary_condition)"]


def check_fluids(tp: fd.FoamDict) -> list[str]:
    """Warnings on the fluid properties of constant/transportProperties."""
    out = []
    phases = _phases(tp.get("phases"))
    if phases:
        props = {}
        for p in phases:
            sub = tp.get(p)
            sub = sub if isinstance(sub, fd.FoamDict) else fd.FoamDict()
            props[p] = {"nu": _scalar(sub.get("nu")), "rho": _scalar(sub.get("rho"))}
            for key, unit in (("nu", "m2/s"), ("rho", "kg/m3")):
                v = props[p][key]
                if v is not None and v <= 0:
                    out.append(f"{key} of phase '{p}' is {v:g} {unit} in constant/"
                               f"transportProperties: it must be positive")
        if len(phases) == 2:
            (a, pa), (b, pb) = props.items()
            if pa["rho"] is not None and pb["rho"] is not None \
                    and min(pa["rho"], pb["rho"]) > 0 and pa["rho"] <= pb["rho"]:
                out.append(f"phase '{a}' (alpha.{a} = 1, rho {pa['rho']:g} kg/m3) is not denser "
                           f"than '{b}' (rho {pb['rho']:g} kg/m3) in constant/transportProperties: "
                           f"the densities look swapped")
        return out
    nu = _scalar(tp.get("nu"))
    if nu is not None and nu <= 0:
        out.append(f"the kinematic viscosity nu is {nu:g} m2/s in constant/transportProperties: "
                   f"it must be positive")
    return out


#: The role of a boundary condition, by field kind ("U", "T" or "p", which covers p_rgh) and type.
#: A fixedValue velocity is a wall when it is zero and an imposed velocity otherwise.
ROLES = {
    "U": {
        "wall": ("noSlip",),
        "imposed": ("fixedValue", "flowRateInletVelocity", "surfaceNormalFixedValue",
                    "uniformFixedValue", "turbulentInlet", "movingWallVelocity",
                    "rotatingWallVelocity", "fixedMean"),
        "outflow": ("zeroGradient", "inletOutlet", "pressureInletOutletVelocity", "outletInlet",
                    "advective", "fluxCorrectedVelocity", "pressureInletVelocity"),
        "slip": ("slip", "partialSlip", "symmetry", "symmetryPlane"),
        "empty": ("empty", "wedge"),
    },
    "p": {
        "fixed": ("fixedValue", "totalPressure", "uniformFixedValue", "uniformTotalPressure",
                  "prghPressure", "prghTotalPressure", "fixedMean", "fixedMeanOutletInlet"),
        "gradient": ("zeroGradient", "fixedFluxPressure", "fixedFluxExtrapolatedPressure",
                     "symmetry", "symmetryPlane", "slip"),
        "empty": ("empty", "wedge"),
    },
    "T": {
        "held": ("fixedValue", "uniformFixedValue"),
        "insulated": ("zeroGradient",),
        "flux": ("fixedGradient", "uniformFixedGradient"),
        "empty": ("empty", "wedge"),
    },
}
_ROLE_TEXT = {"wall": "a no-slip wall", "imposed": "an imposed velocity",
              "outflow": "an outflow condition", "slip": "a slip or symmetry condition",
              "empty": "an empty (2D) patch", "fixed": "a fixed pressure level",
              "gradient": "a zero-gradient pressure", "held": "a wall at a fixed temperature",
              "insulated": "an insulated wall", "flux": "a wall with a given heat flux"}
_CONSEQUENCE = {
    ("wall", "slip"): "the wall no longer slows the flow, so there is no boundary layer",
    ("wall", "outflow"): "fluid can now cross the wall",
    ("wall", "imposed"): "the wall now moves or blows fluid",
    ("imposed", "outflow"): "no velocity is imposed there any more: nothing drives the flow",
    ("imposed", "wall"): "the patch no longer drives the flow",
    ("outflow", "wall"): "the fluid can no longer leave the domain there",
    ("outflow", "imposed"): "the velocity is now imposed at the exit",
    ("fixed", "gradient"): "the pressure level is no longer fixed on this patch",
    ("gradient", "fixed"): "the pressure is now imposed on this patch",
    ("held", "insulated"): "no heat crosses this wall any more",
    ("insulated", "held"): "heat now crosses this wall",
    ("insulated", "flux"): "heat now crosses this wall",
}


def bc_role(kind: str, spec: fd.FoamDict) -> tuple[str, str]:
    """(role, type) of one boundary condition; an unknown type is its own role."""
    typ = str(spec.get("type", "")).strip()
    if kind == "U" and typ == "fixedValue":
        u = fd.parse_uniform(spec.get("value"))
        if isinstance(u, list) and u and all(x == 0 for x in u):
            return "wall", typ
    for role, types in ROLES[kind].items():
        if typ in types:
            return role, typ
    return f"type {typ or '(none)'}", typ


def check_boundaries(path: Path, reference: dict, skip: tuple = ()) -> list[str]:
    """Warnings for the patches whose velocity or pressure condition has another role than in
    the template. A missing file or patch is left to inspect_case (problems_found); the
    (file, patch) pairs in `skip` are checked elsewhere (the inflow)."""
    out = []
    for rel, patches in reference.items():
        bf = _read(path / rel, "boundaryField")
        if not isinstance(bf, fd.FoamDict):
            continue
        kind = rel[-1] if rel in ("0/U", "0/T") else "p"
        for patch, ref_role in patches.items():
            spec = bf.get(patch)
            if not isinstance(spec, fd.FoamDict) or (rel, patch) in skip:
                continue
            role, typ = bc_role(kind, spec)
            if role == ref_role:
                continue
            what = _ROLE_TEXT.get(role, f"a condition of type '{typ}'")
            why = _CONSEQUENCE.get((ref_role, role))
            out.append(f"patch '{patch}' of {rel} is now {what} ({typ}), where the template has "
                       f"{_ROLE_TEXT[ref_role]}" + (f": {why}" if why else "")
                       + "; if this is not intended, set it back (set_boundary_condition)")
    return out


def _phases(raw) -> list[str]:
    if not isinstance(raw, str):
        return []
    return raw.strip().strip("()").split()


def _read(file: Path, entry: str | None = None):
    """The parsed file (or one entry of it); None if it is missing or cannot be parsed (the
    syntax errors are reported by inspect_case)."""
    try:
        d = fd.parse(file.read_text(errors="replace"))
    except (FileNotFoundError, FoamSyntaxError):
        return None
    return fd.get(d, entry) if entry else d


def plausibility(path: Path) -> dict:
    """Warnings on the physical settings of the case folder `path` (see the module docstring),
    and the list of what was checked."""
    template = TEMPLATES.get(load_meta(path).get("template"))
    reference = template.reference if template else {}
    warnings: list[str] = []
    checked: list[str] = []
    if "gravity" in reference:
        checked.append("gravity")
        if (path / "constant/g").is_file():
            warnings += check_gravity(_numbers(_read(path / "constant/g", "value")),
                                      reference["gravity"])
        else:
            warnings.append("constant/g is missing: the template needs gravity "
                            f"{_fmt(reference['gravity'])} m/s2 (restore_from_template)")
    inflow = reference.get("inflow")
    if inflow:
        spec = _read(path / "0/U", f"boundaryField/{inflow['patch']}")
        u = fd.parse_uniform(spec.get("value")) if isinstance(spec, fd.FoamDict) \
            and spec.get("type") == "fixedValue" else None
        if isinstance(u, list) and len(u) == 3:   # other inlet conditions are not checked
            checked.append("inflow direction")
            warnings += check_inflow(u, inflow["direction"], inflow["patch"])
    tp = _read(path / "constant/transportProperties")
    if isinstance(tp, fd.FoamDict):
        checked.append("fluid properties")
        warnings += check_fluids(tp)
    if reference.get("boundaries"):
        checked.append("boundary condition roles")
        # a fixed inlet velocity is judged by the inflow check; any other inlet condition here
        skip = (("0/U", inflow["patch"]),) if "inflow direction" in checked else ()
        warnings += check_boundaries(path, reference["boundaries"], skip)
    return {"warnings": warnings, "checked": checked}
