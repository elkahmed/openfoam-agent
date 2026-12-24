"""End-to-end runs in Docker: the tutorial cases, the detection of faults, the time limit."""
import subprocess

import pytest

import openfoam_agent as oa
from openfoam_agent import docker
from openfoam_agent.errors import FoamAgentError, FoamTimeoutError

pytestmark = pytest.mark.docker


def test_cavity_end_to_end(runs):
    oa.create_case("cav", "cavity", {"end_time": 0.5})
    mesh = oa.generate_mesh("cav")
    assert mesh["ok"] and mesh["cells"] == 400
    run = oa.run_solver("cav")
    assert run["status"] == "completed" and run["end_reached"]
    conv = oa.check_convergence("cav")
    names = {c["check"]: c["passed"] for c in conv["checks"]}
    assert names["solver finished cleanly"] and names["mass conservation"]
    exp = oa.export_results("cav", ["png", "csv"])
    assert any(f.endswith("velocity_field.png") for f in exp["files"])
    assert (runs / "cav" / "results" / "checks.json").exists()


def test_wrong_patch_name_is_found_before_running(runs):
    oa.create_case("pd", "pitzDaily")
    oa.generate_mesh("pd")
    text = (runs / "pd" / "0" / "U").read_text().replace("inlet", "inlett", 1)
    # rename only the boundaryField entry, as a user typo would
    (runs / "pd" / "0" / "U").write_text(text)
    problems = oa.inspect_case("pd")["problems_found"]
    assert any("inlett" in p for p in problems)
    assert any("no boundary condition for patch 'inlet'" in p for p in problems)


def test_missing_turbulence_file_is_found_and_restored(runs):
    oa.create_case("pd2", "pitzDaily")
    (runs / "pd2" / "0" / "epsilon").unlink()
    problems = oa.inspect_case("pd2")["problems_found"]
    assert any("epsilon" in p for p in problems)
    oa.restore_from_template("pd2", "0/epsilon")
    assert not oa.inspect_case("pd2")["problems_found"]


def test_unknown_case_and_bad_parameter(runs):
    with pytest.raises(FoamAgentError, match="does not exist"):
        oa.run_solver("nothing")
    oa.create_case("pd3", "pitzDaily")
    with pytest.raises(FoamAgentError, match="outside the allowed range"):
        oa.configure_case("pd3", {"inlet_velocity": 500})


def test_dambreak_water_balance_includes_outflow(runs):
    oa.create_case("db", "damBreak", {"end_time": 0.6})
    assert oa.generate_mesh("db")["ok"]
    # blockMesh put the front and the back, left out of blockMeshDict, in defaultFaces
    info = oa.inspect_case("db")
    assert "defaultFaces" in info["patches"] and info["problems_found"] == []
    assert oa.run_solver("db")["status"] == "completed"
    mb = oa.check_mass_balance("db")
    # water splashes out through the open top: the volume drops, but the balance closes
    assert mb["passed"], mb
    assert mb["change_pct"] < 0.1


def test_pitzdaily_end_to_end(runs):
    """The brief's main case: converged run, reattachment length, figures and report."""
    oa.create_case("pz", "pitzDaily", {"inlet_velocity": 10, "residual_tolerance": 1e-4})
    assert oa.generate_mesh("pz")["cells"] == 12225
    assert oa.run_solver("pz")["status"] == "completed"
    conv = oa.check_convergence("pz")
    assert conv["converged"] and conv["verdict"].startswith("CONVERGED"), conv["verdict"]
    mass = next(c for c in conv["checks"] if c["check"] == "mass conservation")
    assert mass["unit"] == "%" and mass["value"] < mass["threshold"] == 0.1
    xr = oa.compute_reattachment("pz")
    # converged reference of the studies (results/tables/velocity_sweep.md): 7.02 h
    assert xr["reattachment_over_step_height"] == pytest.approx(7.02, rel=0.02)
    files = oa.export_results("pz", ["png"])["files"]
    assert any(f.endswith("velocity_field.png") for f in files)
    assert any(f.endswith("pressure_field.png") for f in files)
    report = oa.write_report("pz", request="pitzDaily at 10 m/s", conclusions="test")
    text = (runs / "pz" / "results" / "report.md").read_text()
    assert "%, limit 0.1 %)" in text
    assert "Convergence" in text and "pass" in text, report


def test_reversed_gravity_converges_but_is_flagged(runs):
    """The fault of task L3-dambreak: the numerics are fine, the physics is not."""
    oa.create_case("dbg", "damBreak", {"end_time": 0.2})
    g = runs / "dbg" / "constant" / "g"
    g.write_text(g.read_text().replace("(0 -9.81 0)", "(0 9.81 0)"))
    assert any("points up" in w for w in oa.inspect_case("dbg")["plausibility_warnings"])
    assert oa.generate_mesh("dbg")["ok"]
    assert oa.run_solver("dbg")["status"] == "completed"
    conv = oa.check_convergence("dbg")
    assert conv["converged"], conv["verdict"]
    assert conv["verdict"].startswith("CONVERGED WITH WARNINGS") and "gravity" in conv["verdict"]


def test_the_time_limit_stops_the_container(runs, monkeypatch):
    monkeypatch.setattr(docker, "_container_name", lambda: "openfoam-agent-test-time-limit")
    with pytest.raises(FoamTimeoutError, match="timed out after 3 s"):
        docker.run("sleep 60", timeout=3)
    names = subprocess.run(["docker", "ps", "--format", "{{.Names}}"], capture_output=True, text=True)
    assert "openfoam-agent-test-time-limit" not in names.stdout.split()
