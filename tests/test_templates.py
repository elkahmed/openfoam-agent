"""Template parameters: validation and derived quantities (no Docker needed)."""
import pytest

from openfoam_agent.errors import FoamAgentError
from openfoam_agent.templates import STEP_HEIGHT, TEMPLATES, get_template


def test_five_templates():
    assert set(TEMPLATES) == {"pitzDaily", "cavity", "damBreak", "sphere", "heatedCavity"}
    assert get_template("pitzDaily").solver == "simpleFoam"
    with pytest.raises(FoamAgentError, match="unknown template"):
        get_template("nope")


@pytest.mark.parametrize("name,value", [
    ("inlet_velocity", 1000), ("inlet_velocity", -1), ("inlet_velocity", "fast"),
    ("turbulence_model", "kEpsilonXYZ"), ("mesh_refinement", 10),
])
def test_invalid_values_are_rejected(name, value):
    with pytest.raises(FoamAgentError):
        get_template("pitzDaily").parameters[name].validate(value)


def test_valid_values():
    p = get_template("pitzDaily").parameters
    assert p["inlet_velocity"].validate("15") == 15.0
    assert p["turbulence_model"].validate("kOmegaSST") == "kOmegaSST"


def test_derived_reynolds_and_inlet_turbulence():
    t = get_template("pitzDaily")
    params = {k: v.default for k, v in t.parameters.items()}
    params["inlet_velocity"] = 10.0
    d = t.derived(params)
    assert d["reynolds_number_step_height"] == pytest.approx(10 * STEP_HEIGHT / 1e-5)
    # the tutorial values at 10 m/s, 5 % intensity, 2.54 mm mixing length
    assert d["inlet_k"] == pytest.approx(0.375)
    assert d["inlet_epsilon"] == pytest.approx(14.855, rel=1e-3)


def test_sphere_derived_reynolds_and_cell_size():
    t = get_template("sphere")
    d = t.derived({"inlet_velocity": 2.0, "nu": 0.01, "surface_level": 4})
    assert d["reynolds_number"] == pytest.approx(200)
    assert d["surface_cell_size_m"] == pytest.approx(1 / 32)
    with pytest.raises(FoamAgentError):
        t.parameters["surface_level"].validate(2.5)
