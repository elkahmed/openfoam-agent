"""Create, inspect and modify cases.

A case is a folder under the runs root, created from a template (see
templates.py). Every change is recorded in the run history.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

from . import config, docker, history
from . import foamdict as fd
from .errors import FoamAgentError, FoamSyntaxError
from .physics import plausibility
from .templates import TEMPLATES, get_template, load_meta, save_meta, _blocks

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_CACHE = config.REPO_ROOT / ".cache" / "templates"
#: fields each turbulence model needs in 0/ (besides U and p)
MODEL_FIELDS = {
    "kEpsilon": ("k", "epsilon", "nut"), "realizableKE": ("k", "epsilon", "nut"),
    "RNGkEpsilon": ("k", "epsilon", "nut"), "kOmegaSST": ("k", "omega", "nut"),
    "kOmega": ("k", "omega", "nut"), "SpalartAllmaras": ("nuTilda", "nut"),
}


def case_dir(name: str, must_exist: bool = True) -> Path:
    if not isinstance(name, str) or not _NAME.match(name):
        raise FoamAgentError(f"invalid case name {name!r}: use letters, digits, '_', '-' or '.'")
    path = config.runs_root() / name
    if must_exist and not path.is_dir():
        existing = sorted(p.name for p in config.runs_root().iterdir()
                          if p.is_dir() and not p.name.startswith("."))
        raise FoamAgentError(f"case '{name}' does not exist. Existing cases: {existing}. "
                             f"Create it with create_case.")
    return path


def case_file(name: str, rel: str, must_exist: bool = True) -> Path:
    """Path of a file inside a case; refuses paths that leave the case folder."""
    root = case_dir(name)
    rel = str(rel).strip().lstrip("/")
    path = (root / rel).resolve()
    if root.resolve() not in path.parents and path != root.resolve():
        raise FoamAgentError(f"path {rel!r} is outside the case folder")
    if must_exist and not path.is_file():
        raise FoamAgentError(f"file {rel!r} does not exist in case '{name}'")
    return path


def _built_source(t) -> Path:
    """Base case of a template that is written by code (Template.build), in a cache folder
    named after its content: a change to the code gives a new folder, and parallel callers
    never see a half-written one."""
    _CACHE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=_CACHE) as tmp:
        work = Path(tmp) / "case"
        t.build(work)
        digest = hashlib.sha256()
        for f in sorted(work.rglob("*")):
            if f.is_file():
                digest.update(str(f.relative_to(work)).encode() + b"\0" + f.read_bytes())
        src = _CACHE / f"{t.name}-{digest.hexdigest()[:12]}"
        if not src.is_dir():
            try:
                os.rename(work, src)
            except OSError:          # written meanwhile by another process: same content
                pass
    return src


def _template_source(template: str) -> Path:
    """Local copy of the tutorial (copied once from the Docker image), or the base case of a
    template written by code."""
    t = get_template(template)
    if t.build is not None:
        return _built_source(t)
    src = _CACHE / template
    if not src.is_dir():
        _CACHE.mkdir(parents=True, exist_ok=True)
        proc = docker.run(f'cp -r "$FOAM_TUTORIALS/{t.tutorial}" "/runs/{template}"', root=_CACHE)
        if proc.returncode != 0 or not src.is_dir():
            raise FoamAgentError(f"could not copy tutorial {t.tutorial}: {proc.stderr.strip()[-500:]}")
    return src


# --- tools -----------------------------------------------------------------------

def list_templates() -> dict:
    return {name: t.describe() for name, t in TEMPLATES.items()}


def create_case(name: str, template: str, parameters: dict | None = None,
                overwrite: bool = False) -> dict:
    """Copy a template into a new case and optionally set its parameters."""
    t = get_template(template)
    if parameters:  # validate before touching anything
        unknown = set(parameters) - set(t.parameters)
        if unknown:
            raise FoamAgentError(f"unknown parameter(s) {sorted(unknown)} for template '{template}'. "
                                 f"Allowed: {sorted(t.parameters)}")
        for k, v in parameters.items():
            t.parameters[k].validate(v)
    dest = case_dir(name, must_exist=False)
    if dest.exists():
        if not overwrite:
            raise FoamAgentError(f"case '{name}' already exists; choose another name or set "
                                 f"overwrite=true to replace it")
        shutil.rmtree(dest)
    shutil.copytree(_template_source(template), dest)
    blocks = _blocks((dest / "system/blockMeshDict").read_text())
    save_meta(dest, {"template": template, "tutorial": t.tutorial, "image": config.IMAGE,
                     "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
                     "original_blocks": [list(b) for b in blocks], "mesh_refinement": 1.0})
    t.setup(dest)
    history.record(name, "create_case", template=template)
    changes = configure_case(name, parameters)["changes"] if parameters else []
    return {"case": name, "template": template, "solver": t.solver, "path": str(dest),
            "changes": changes, "parameters": current_parameters(name),
            "next_step": "generate_mesh"}


def list_cases() -> list[dict]:
    out = []
    for p in sorted(config.runs_root().iterdir()):
        if not p.is_dir() or p.name.startswith(".") or not (p / "system").is_dir():
            continue
        meta = load_meta(p)
        last = history.read(p.name, last=1)
        out.append({"case": p.name, "template": meta.get("template"),
                    "meshed": (p / "constant/polyMesh/faces").exists(),
                    "time_dirs": _time_dirs(p),
                    "last_action": last[0]["action"] if last else None})
    return out


def _time_dirs(path: Path) -> list[str]:
    def is_time(s):
        try:
            float(s)
            return True
        except ValueError:
            return False
    names = [p.name for p in path.iterdir() if p.is_dir() and is_time(p.name)]
    return sorted(names, key=float)


def current_parameters(name: str) -> dict:
    path = case_dir(name)
    meta = load_meta(path)
    t = TEMPLATES.get(meta.get("template"))
    if t is None:
        return {}
    params = t.read(path)
    return {"values": params, "derived": t.derived(params)}


def configure_case(name: str, parameters: dict) -> dict:
    """Set template parameters (inlet velocity, turbulence model, ...)."""
    path = case_dir(name)
    meta = load_meta(path)
    t = TEMPLATES.get(meta.get("template"))
    if t is None:
        raise FoamAgentError("this case was not created from a template; use set_parameter or "
                             "set_boundary_condition")
    if not parameters:
        raise FoamAgentError(f"no parameters given. Allowed: {t.describe()['parameters']}")
    unknown = set(parameters) - set(t.parameters)
    if unknown:
        raise FoamAgentError(f"unknown parameter(s) {sorted(unknown)} for template '{t.name}'. "
                             f"Allowed: {sorted(t.parameters)}")
    values = {k: t.parameters[k].validate(v) for k, v in parameters.items()}
    changes = []
    for k, v in values.items():
        changes += t.apply(path, k, v)
    current = current_parameters(name)
    history.record(name, "configure_case", parameters=values)
    out = {"case": name, "changes": changes, "parameters": current}
    if "warning" in current.get("derived", {}):
        out["warning"] = current["derived"]["warning"]
    if any(k == "mesh_refinement" or k == "mesh_cells" for k in values):
        out["note"] = "the mesh changed: run generate_mesh again before run_solver"
    return out


def _format_value(value) -> str:
    if isinstance(value, (list, tuple)):
        return "uniform " + fd.format_vector(value)
    if isinstance(value, (int, float)):
        return f"uniform {value:g}"
    return str(value)


def _snappy_patches(path: Path) -> dict[str, str]:
    """Patches that snappyHexMesh will add: one per refinement surface (type from patchInfo)."""
    shm = path / "system" / "snappyHexMeshDict"
    if not shm.exists():
        return {}
    try:
        surfaces = fd.get(fd.parse(shm.read_text()), "castellatedMeshControls/refinementSurfaces")
    except FoamSyntaxError:
        return {}
    if not isinstance(surfaces, fd.FoamDict):
        return {}
    out = {}
    for n, spec in surfaces.items():
        info = spec.get("patchInfo") if isinstance(spec, fd.FoamDict) else None
        out[n] = str(info.get("type", "wall")) if isinstance(info, fd.FoamDict) else "wall"
    return out


def mesh_patches(name: str) -> dict[str, str]:
    """Patch name -> type, from the mesh if it exists, otherwise from blockMeshDict (and the
    surfaces of snappyHexMeshDict, which become patches when the mesh is made)."""
    path = case_dir(name)
    patches = fd.read_patches(path)
    if patches:
        return {k: v["type"] for k, v in patches.items()}
    bmd = path / "system" / "blockMeshDict"
    if bmd.exists():
        try:
            d = fd.parse(bmd.read_text())
        except FoamSyntaxError:
            return {}
        raw = d.get("boundary")
        if isinstance(raw, str):
            out = {n: dict(re.findall(r"(\w+)\s+([^;]+);", b)).get("type", "patch")
                   for n, b in re.findall(r"([\w.:-]+)\s*\{([^{}]*)", raw)}
            return {**out, **_snappy_patches(path)}
    return {}


def _default_patch(name: str) -> set[str]:
    """Before the mesh exists: the patch that blockMesh makes for the faces left out of
    'boundary', such as the front and the back of damBreak. It may carry boundary conditions."""
    path = case_dir(name)
    bmd = path / "system" / "blockMeshDict"
    if fd.read_patches(path) or not bmd.exists():
        return set()
    try:
        return {str(fd.get(fd.parse(bmd.read_text()), "defaultPatch/name") or "defaultFaces")}
    except FoamSyntaxError:
        return set()


def set_boundary_condition(name: str, field: str, patch: str, type: str, value=None,
                           extra: dict | None = None) -> dict:
    """Replace the boundary condition of one patch in 0/<field>."""
    path = case_dir(name)
    rel = f"0/{field}"
    fpath = path / rel
    if not fpath.exists():
        fields = sorted(p.name for p in (path / "0").iterdir()) if (path / "0").is_dir() else []
        raise FoamAgentError(f"field file {rel} does not exist. Fields in 0/: {fields}")
    patches = mesh_patches(name)
    if patches and patch not in patches and patch not in _default_patch(name):
        raise FoamAgentError(f"patch '{patch}' is not in the mesh. Patches: {sorted(patches)}")
    if not re.fullmatch(r"[A-Za-z][\w:]*", type or ""):
        raise FoamAgentError(f"invalid boundary condition type {type!r}")
    entries = {"type": type}
    for k, v in (extra or {}).items():
        if isinstance(v, (list, tuple)):
            entries[str(k)] = fd.format_vector(v)
        elif isinstance(v, (int, float)):
            entries[str(k)] = f"{v:g}"
        else:
            entries[str(k)] = str(v)
    if value is not None:
        entries["value"] = _format_value(value)
    text = fpath.read_text()
    old = fd.get(fd.parse(text), f"boundaryField/{patch}")
    old_entries = dict(old) if isinstance(old, fd.FoamDict) else None
    fpath.write_text(fd.set_dict(text, f"boundaryField/{patch}", entries))
    history.record(name, "set_boundary_condition", field=field, patch=patch, new=entries)
    return {"case": name, "file": rel, "patch": patch, "old": old_entries, "new": entries}


def set_parameter(name: str, file: str, entry: str, value: str) -> dict:
    """Set any dictionary entry, e.g. file='system/controlDict', entry='endTime', value='500'.

    Nested entries use '/': entry='SIMPLE/residualControl/p'."""
    path = case_file(name, file)
    text = path.read_text()
    try:
        old = fd.get(fd.parse(text), entry)
        new_text = fd.set_entry(text, entry, str(value))
    except (KeyError, FoamSyntaxError) as exc:
        raise FoamAgentError(f"cannot set {entry} in {file}: {exc}") from None
    path.write_text(new_text)
    history.record(name, "set_parameter", file=file, entry=entry, old=old if isinstance(old, str)
                   else None, new=str(value))
    return {"case": name, "file": file, "entry": entry,
            "old": old if isinstance(old, str) else None, "new": str(value)}


def read_case_file(name: str, file: str, tail_lines: int | None = None,
                   max_chars: int = 20000) -> dict:
    path = case_file(name, file)
    text = path.read_text(errors="replace")
    if tail_lines:
        text = "\n".join(text.splitlines()[-int(tail_lines):])
    truncated = len(text) > max_chars
    return {"file": file, "lines": text.count("\n") + 1, "truncated": truncated,
            "content": text[:max_chars] + ("\n... [truncated]" if truncated else "")}


def edit_case_file(name: str, file: str, old_text: str, new_text: str) -> dict:
    """Replace one exact occurrence of old_text in a case file."""
    path = case_file(name, file)
    text = path.read_text()
    count = text.count(old_text)
    if count != 1:
        raise FoamAgentError(f"old_text occurs {count} times in {file}; it must occur exactly once")
    path.write_text(text.replace(old_text, new_text, 1))
    history.record(name, "edit_case_file", file=file, old=old_text[:200], new=new_text[:200])
    return {"case": name, "file": file, "replaced": True}


def restore_from_template(name: str, file: str) -> dict:
    """Copy one file back from the case's template (e.g. a deleted 0/epsilon)."""
    path = case_dir(name)
    meta = load_meta(path)
    if meta.get("template") not in TEMPLATES:
        raise FoamAgentError("this case has no template to restore from")
    rel = str(file).strip().lstrip("/")
    src = (_template_source(meta["template"]) / rel)
    if meta["template"] == "damBreak" and rel.startswith("0/"):
        src = _template_source("damBreak") / ("0.orig/" + rel[2:])
    if not src.is_file():
        raise FoamAgentError(f"the template '{meta['template']}' has no file {rel}")
    dest = case_file(name, rel, must_exist=False)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    history.record(name, "restore_from_template", file=rel)
    return {"case": name, "file": rel, "restored_from": meta["template"],
            "note": "the template value is restored; re-apply any change you made to this file"}


def inspect_case(name: str) -> dict:
    """Summary of a case: files, solver, parameters, boundary conditions, mesh, numerics,
    plus the problems that can be found without running anything."""
    path = case_dir(name)
    meta = load_meta(path)
    out: dict = {"case": name, "template": meta.get("template")}
    out["files"] = {d: sorted(p.name for p in (path / d).iterdir())
                    for d in ("0", "constant", "system") if (path / d).is_dir()}
    out["time_dirs"] = _time_dirs(path)
    out["logs"] = sorted(p.name for p in path.glob("log.*"))
    problems: list[str] = []
    parsed: dict[str, fd.FoamDict] = {}
    for d in ("0", "constant", "system"):
        for p in sorted((path / d).glob("*")) if (path / d).is_dir() else []:
            if p.is_file() and p.name not in ("monitors",):
                try:
                    parsed[f"{d}/{p.name}"] = fd.parse(p.read_text(errors="replace"))
                except FoamSyntaxError as exc:
                    problems.append(f"{d}/{p.name}: syntax error, {exc}")
    cd = parsed.get("system/controlDict")
    if cd is None and "system/controlDict" not in [pr.split(":")[0] for pr in problems]:
        problems.append("system/controlDict is missing")
    if cd is not None:
        out["control"] = {k: cd.get(k) for k in ("application", "startTime", "endTime", "deltaT",
                                                 "writeControl", "writeInterval", "adjustTimeStep",
                                                 "maxCo") if isinstance(cd.get(k), str)}
    tp = parsed.get("constant/transportProperties")
    turb = parsed.get("constant/turbulenceProperties") or parsed.get("constant/momentumTransport")
    physics = {}
    if tp is not None:
        physics["nu"] = tp.get("nu") if isinstance(tp.get("nu"), str) else None
    if turb is not None:
        physics["simulationType"] = turb.get("simulationType")
        model = fd.get(turb, "RAS/RASModel") or fd.get(turb, "RAS/model")
        if model:
            physics["RASModel"] = model
            needed = MODEL_FIELDS.get(model)
            have = set(out["files"].get("0", []))
            if needed:
                missing = [f for f in needed if f not in have]
                if missing:
                    problems.append(f"turbulence model {model} needs 0/{', 0/'.join(missing)}, "
                                    f"which is missing")
            elif physics.get("simulationType") == "RAS":
                problems.append(f"unknown or unusual RAS model '{model}' "
                                f"(known: {sorted(MODEL_FIELDS)})")
    out["physics"] = physics
    patches = mesh_patches(name)
    out["patches"] = patches
    known = set(patches) | _default_patch(name)
    bcs = {}
    for key, d in parsed.items():
        if not key.startswith("0/"):
            continue
        bf = d.get("boundaryField")
        if not isinstance(bf, fd.FoamDict):
            problems.append(f"{key}: no boundaryField")
            continue
        field_bcs = {}
        for patch, spec in bf.items():
            if isinstance(spec, fd.FoamDict):
                field_bcs[patch] = _bc_summary(spec)
        bcs[key[2:]] = field_bcs
        if patches:
            names = set(field_bcs)
            regex = [k for k in bf.regex_keys]
            for p in patches:
                if p not in names and not any(re.fullmatch(r, p) for r in regex if _safe(r)):
                    problems.append(f"{key}: no boundary condition for patch '{p}'")
            for p in names - known:
                if p not in bf.regex_keys:
                    problems.append(f"{key}: boundary condition for '{p}', which is not a mesh "
                                    f"patch (patches: {sorted(patches)})")
    out["boundary_conditions"] = bcs
    fvs = parsed.get("system/fvSolution")
    if fvs is not None:
        algo = next((a for a in ("SIMPLE", "PISO", "PIMPLE") if a in fvs), None)
        numerics = {"algorithm": algo}
        if algo and isinstance(fvs[algo], fd.FoamDict):
            numerics["settings"] = {k: v for k, v in fvs[algo].items() if isinstance(v, str)}
            rc = fvs[algo].get("residualControl")
            if isinstance(rc, fd.FoamDict):
                numerics["residualControl"] = {k: v for k, v in rc.items() if isinstance(v, str)}
        rf = fvs.get("relaxationFactors")
        if isinstance(rf, fd.FoamDict):
            numerics["relaxationFactors"] = {
                f"{grp}/{k}": v for grp, sub in rf.items() if isinstance(sub, fd.FoamDict)
                for k, v in sub.items() if isinstance(v, str)}
        sch = parsed.get("system/fvSchemes")
        if sch is not None:
            numerics["ddt"] = fd.get(sch, "ddtSchemes/default")
            numerics["div(phi,U)"] = fd.get(sch, "divSchemes/div(phi,U)")
        out["numerics"] = numerics
    if (path / "constant/polyMesh/faces").exists():
        mesh = {"generated": True}
        log = path / "log.checkMesh"
        if log.exists():
            from .logs import parse_checkmesh
            cm = parse_checkmesh(log.read_text(errors="replace"))
            mesh.update({k: cm[k] for k in ("cells", "mesh_ok", "max_non_orthogonality",
                                            "max_skewness")})
        out["mesh"] = mesh
    else:
        out["mesh"] = {"generated": False}
    if meta.get("template") in TEMPLATES:
        out["parameters"] = current_parameters(name)
    out["problems_found"] = problems
    out["plausibility_warnings"] = plausibility(path)["warnings"]
    last = history.read(name, last=5)
    out["recent_history"] = [{k: e[k] for k in ("time", "action") if k in e} for e in last]
    return out


#: boundary types whose 'value' entry is only an initial guess (computed at run time)
_VALUE_IS_INITIAL = ("WallFunction", "calculated", "turbulentIntensityKineticEnergyInlet",
                     "turbulentMixingLength")


def _bc_summary(spec: fd.FoamDict) -> str:
    """One-line description of a boundary condition: type and the entries that set it."""
    t = spec.get("type")
    parts = [t if isinstance(t, str) else "(no type)"]
    for k in ("intensity", "mixingLength", "inletValue", "p0", "uniformValue", "gradient"):
        v = spec.get(k)
        if isinstance(v, str):
            parts.append(f"{k} {v[:40]}")
    v = spec.get("value")
    if len(parts) == 1 and isinstance(v, str) and "nonuniform" not in v \
            and not any(s in parts[0] for s in _VALUE_IS_INITIAL):
        parts.append(v[:60])
    return " ".join(parts)


def _safe(regex: str) -> bool:
    try:
        re.compile(regex)
        return True
    except re.error:
        return False
