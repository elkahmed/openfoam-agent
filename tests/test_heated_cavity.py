"""The heated cavity template: written by code, solved with a temperature equation. The first
tests need no Docker; the last one runs the case on a coarse mesh."""
import pytest

import openfoam_agent as oa
from openfoam_agent import checks
from openfoam_agent import foamdict as fd


def test_heated_case_is_created_from_code(runs):
    out = oa.create_case("hot", "heatedCavity", {"temperature_difference": 0.1, "mesh_cells": 40})
    assert out["parameters"]["values"]["temperature_difference"] == pytest.approx(0.1)
    assert out["parameters"]["derived"]["rayleigh_number"] == pytest.approx(1e4, rel=1e-3)
    path = runs / "hot"
    t = fd.parse((path / "0/T").read_text())
    assert fd.get(t, "boundaryField/hotWall/value") == "uniform 300.05"
    assert fd.get(t, "boundaryField/coldWall/value") == "uniform 299.95"
    assert "(40 40 1)" in (path / "system/blockMeshDict").read_text()
    assert '#include "monitors"' in (path / "system/controlDict").read_text()
    info = oa.inspect_case("hot")
    assert info["problems_found"] == [] and info["plausibility_warnings"] == []


def test_a_high_rayleigh_number_gives_a_warning(runs):
    oa.create_case("hot", "heatedCavity")
    out = oa.configure_case("hot", {"temperature_difference": 30})
    assert "up to 1e6" in out["warning"]


def test_an_insulated_hot_wall_is_flagged(runs):
    oa.create_case("hot", "heatedCavity")
    oa.set_boundary_condition("hot", "T", "hotWall", "zeroGradient")
    warnings = oa.inspect_case("hot")["plausibility_warnings"]
    assert len(warnings) == 1 and "hotWall" in warnings[0] and "no heat crosses" in warnings[0]


def _monitor(case, name, values):
    out = case / "postProcessing" / name / "0"
    out.mkdir(parents=True)
    (out / "surfaceFieldValue.dat").write_text(
        "# Time  areaNormalAverage(gradT)\n" + "".join(f"{i + 1} {v}\n" for i, v in enumerate(values)))


@pytest.mark.parametrize("cold, passed", [(-45.18, True), (-45.0, False)])
def test_nusselt_number_and_heat_balance_from_the_monitors(runs, cold, passed):
    oa.create_case("hot", "heatedCavity")
    _monitor(runs / "hot", "hotWallGradT", [60.0, 45.19])
    _monitor(runs / "hot", "coldWallGradT", [-10.0, cold])
    # 45.19 K/m over 0.1 m, for 1 K between the walls
    assert checks.key_quantity_series("hot")["nusselt_number"]["y"][-1] == pytest.approx(4.519)
    balance = checks.check_heat_balance("hot")
    assert balance["imbalance_pct"] == pytest.approx(100 * (45.19 + cold) / 45.19)
    assert balance["passed"] is passed


@pytest.mark.docker
def test_heated_cavity_end_to_end(runs):
    """40 x 40 cells at Ra = 1e5: converges in about 150 iterations, with a Nusselt number 2 %
    above the value of de Vahl Davis (4.519)."""
    oa.create_case("hot", "heatedCavity", {"mesh_cells": 40})
    mesh = oa.generate_mesh("hot")
    assert mesh["ok"] and mesh["cells"] == 1600
    assert oa.run_solver("hot")["status"] == "completed"
    conv = oa.check_convergence("hot")
    assert conv["verdict"].startswith("CONVERGED: "), conv["verdict"]
    assert {c["check"]: c["passed"] for c in conv["checks"]}["heat conservation"]
    nusselt = oa.check_key_quantities("hot")["final"]
    assert nusselt == pytest.approx(4.519, rel=0.03)
    oa.write_report("hot", request="heated cavity, 1 K between the walls")
    assert (runs / "hot/results/temperature_field.png").exists()
    text = (runs / "hot/results/report.md").read_text()
    assert "Average Nusselt number of the hot wall" in text and "heat conservation" in text
