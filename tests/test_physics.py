"""Physical plausibility checks (physics.py): settings that a converged run cannot vouch for.
No Docker needed: the cases are written by hand."""
import json

import pytest

import openfoam_agent as oa
from openfoam_agent import foamdict as fd
from openfoam_agent import physics

G = (0.0, -9.81, 0.0)


def _case(tmp_path, template, files):
    case = tmp_path / "case"
    for rel, text in files.items():
        (case / rel).parent.mkdir(parents=True, exist_ok=True)
        (case / rel).write_text(text)
    (case / "case.json").write_text(json.dumps({"template": template}))
    return case


@pytest.mark.parametrize("g, expected", [
    ((0, -9.81, 0), None),
    ((0, -9.7, 0), None),                   # 1 % weaker: within the tolerance
    ((3, -9.3, 0), None),                   # 18 degrees off: within the tolerance
    ((0, 9.81, 0), "points up instead of down"),
    ((9.81, 0, 0), "90 degrees away"),
    ((0, -1.62, 0), "83 % away"),           # the Moon: magnitude only
    ((0, 0, 0), "gravity is zero"),
])
def test_gravity(g, expected):
    warnings = physics.check_gravity(list(g), G)
    if expected is None:
        assert warnings == []
    else:
        assert len(warnings) == 1 and expected in warnings[0], warnings
        assert "restore_from_template" in warnings[0]


@pytest.mark.parametrize("u, expected", [
    ((10, 0, 0), None),
    ((10, 3, 0), None),                     # 17 degrees: still an inflow
    ((-15, 0, 0), "points out of the domain"),
    ((1, 2, 0), "63 degrees away"),         # mostly along the patch
    ((0, 0, 0), "is zero"),
])
def test_inflow(u, expected):
    warnings = physics.check_inflow(list(u), (1, 0, 0), "inlet")
    if expected is None:
        assert warnings == []
    else:
        assert len(warnings) == 1 and expected in warnings[0], warnings


TWO_PHASE = """phases (water air);
water {{ transportModel Newtonian; nu 1e-06; rho {water}; }}
air {{ transportModel Newtonian; nu 1.48e-05; rho {air}; }}
sigma 0.07;
"""


def test_fluid_properties():
    assert physics.check_fluids(fd.parse(TWO_PHASE.format(water=1000, air=1))) == []
    swapped = physics.check_fluids(fd.parse(TWO_PHASE.format(water=1, air=1000)))
    assert len(swapped) == 1 and "look swapped" in swapped[0]
    negative = physics.check_fluids(fd.parse(TWO_PHASE.format(water=-1000, air=1)))
    assert any("must be positive" in w for w in negative)
    # single phase, with and without dimensions
    assert physics.check_fluids(fd.parse("nu [0 2 -1 0 0 0 0] 1e-05;")) == []
    assert "must be positive" in physics.check_fluids(fd.parse("nu -1e-05;"))[0]


def test_reversed_gravity_of_the_benchmark_is_flagged(tmp_path):
    """The fault of task L3-dambreak: every convergence check passes, this one does not."""
    case = _case(tmp_path, "damBreak", {
        "constant/g": "dimensions [0 1 -2 0 0 0 0];\nvalue (0 9.81 0);\n",
        "constant/transportProperties": TWO_PHASE.format(water=1000, air=1)})
    out = physics.plausibility(case)
    assert out["checked"] == ["gravity", "fluid properties", "boundary condition roles"]
    assert len(out["warnings"]) == 1 and "points up" in out["warnings"][0]
    (case / "constant/g").unlink()
    assert "constant/g is missing" in physics.plausibility(case)["warnings"][0]


def test_inflow_is_checked_only_for_a_fixed_uniform_velocity(tmp_path):
    u = "boundaryField {{ inlet {{ type {type}; value {value}; }} }}\n"
    case = _case(tmp_path, "pitzDaily", {"0/U": u.format(type="fixedValue",
                                                         value="uniform (-10 0 0)")})
    out = physics.plausibility(case)
    assert "inflow direction" in out["checked"] and "out of the domain" in out["warnings"][0]
    (case / "0/U").write_text(u.format(type="flowRateInletVelocity", value="uniform (0 0 0)"))
    assert physics.plausibility(case) == {"warnings": [],
                                          "checked": ["boundary condition roles"]}


def test_unknown_template_and_unreadable_files_do_not_fail(tmp_path):
    case = _case(tmp_path, "custom", {"constant/transportProperties": "nu 1e-05"})  # no ';'
    assert physics.plausibility(case) == {"warnings": [], "checked": []}


@pytest.mark.parametrize("name", ["pitzDaily", "cavity", "damBreak", "sphere", "heatedCavity"])
def test_the_ready_to_run_cases_get_no_warning(runs, name):
    """cases/ holds the cases as the tools create them: no setting differs, and no problem is
    reported before the mesh exists (blockMesh makes the patch defaultFaces of damBreak)."""
    import shutil
    from pathlib import Path
    case = runs / name
    shutil.copytree(Path(__file__).parents[1] / "cases" / name, case)
    if (case / "0.orig").is_dir() and not (case / "0").exists():
        shutil.copytree(case / "0.orig", case / "0")
    (case / "case.json").write_text(json.dumps({"template": name}))
    out = physics.plausibility(case)
    assert out["warnings"] == [] and "boundary condition roles" in out["checked"]
    assert oa.inspect_case(name)["problems_found"] == []


PITZ_U = """boundaryField {{
    inlet {{ type fixedValue; value uniform (10 0 0); }}
    outlet {{ type zeroGradient; }}
    upperWall {{ type noSlip; }}
    lowerWall {{ {lower} }}
    frontAndBack {{ type empty; }}
}}
"""
PITZ_P = """boundaryField {{
    inlet {{ type zeroGradient; }}
    outlet {{ {outlet} }}
    upperWall {{ type zeroGradient; }}
    lowerWall {{ type zeroGradient; }}
    frontAndBack {{ type empty; }}
}}
"""


@pytest.mark.parametrize("lower, outlet, expected", [
    ("type noSlip;", "type fixedValue; value uniform 0;", None),
    ("type fixedValue; value uniform (0 0 0);", "type fixedValue; value uniform 0;", None),
    ("type slip;", "type fixedValue; value uniform 0;", "no longer slows the flow"),
    ("type zeroGradient;", "type fixedValue; value uniform 0;", "can now cross the wall"),
    ("type fixedValue; value uniform (5 0 0);", "type fixedValue; value uniform 0;",
     "now moves or blows"),
    ("type noSlip;", "type zeroGradient;", "pressure level is no longer fixed"),
    ("type noSlip;", "type totalPressure; p0 uniform 0;", None),
    ("type noSlip;", "type myCustomBC;", "a condition of type 'myCustomBC'"),
])
def test_boundary_condition_roles(tmp_path, lower, outlet, expected):
    case = _case(tmp_path, "pitzDaily", {"0/U": PITZ_U.format(lower=lower),
                                         "0/p": PITZ_P.format(outlet=outlet)})
    warnings = physics.plausibility(case)["warnings"]
    if expected is None:
        assert warnings == []
    else:
        assert len(warnings) == 1 and expected in warnings[0], warnings
        assert "set_boundary_condition" in warnings[0]


def test_an_inlet_that_imposes_nothing_is_flagged(tmp_path):
    """The inflow check reads only a fixed velocity; the role check covers the rest."""
    u = PITZ_U.format(lower="type noSlip;").replace(
        "inlet { type fixedValue; value uniform (10 0 0); }", "inlet { type zeroGradient; }")
    case = _case(tmp_path, "pitzDaily", {"0/U": u})
    warnings = physics.plausibility(case)["warnings"]
    assert len(warnings) == 1 and "nothing drives the flow" in warnings[0], warnings


def test_a_lid_that_stops_is_flagged(tmp_path):
    u = """boundaryField { movingWall { type fixedValue; value uniform (0 0 0); }
        fixedWalls { type noSlip; } frontAndBack { type empty; } }"""
    case = _case(tmp_path, "cavity", {"0/U": u})
    warnings = physics.plausibility(case)["warnings"]
    assert len(warnings) == 1 and "movingWall" in warnings[0] \
        and "no longer drives the flow" in warnings[0], warnings
