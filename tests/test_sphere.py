"""The 3D sphere template: written by code, meshed by snappyHexMesh. The first tests need no
Docker; the last one runs the whole case on a coarse mesh."""
import pytest

import openfoam_agent as oa
from openfoam_agent import case as case_mod
from openfoam_agent import foamdict as fd


def test_sphere_case_is_created_from_code(runs):
    out = oa.create_case("sph", "sphere", {"inlet_velocity": 2, "nu": 0.02, "surface_level": 3})
    assert out["parameters"]["values"]["surface_level"] == 3
    assert out["parameters"]["derived"]["reynolds_number"] == pytest.approx(100)
    path = runs / "sph"
    shm = fd.parse((path / "system/snappyHexMeshDict").read_text())
    assert fd.get(shm, "castellatedMeshControls/refinementSurfaces/sphere/level") == "(3 3)"
    assert fd.get(shm, "castellatedMeshControls/refinementRegions/wake/levels") == "((1e15 1))"
    u = fd.parse((path / "0/U").read_text())
    assert fd.get(u, "boundaryField/inlet/value") == "uniform (2 0 0)"
    assert fd.get(u, "internalField") == "uniform (2 0 0)"
    # the drag coefficient is normalised with the new velocity
    assert fd.get(fd.parse((path / "system/monitors").read_text()), "forceCoeffs/magUInf") == "2"
    assert '#include "monitors"' in (path / "system/controlDict").read_text()


def test_sphere_patch_is_known_before_the_mesh_exists(runs):
    """The sphere patch is made by snappyHexMesh: inspect_case must not call it unknown."""
    oa.create_case("sph", "sphere")
    info = oa.inspect_case("sph")
    assert info["problems_found"] == [] and info["plausibility_warnings"] == []
    assert case_mod.mesh_patches("sph")["sphere"] == "wall"


def test_sphere_made_slip_is_flagged(runs):
    oa.create_case("sph", "sphere")
    oa.set_boundary_condition("sph", "U", "sphere", "slip")
    warnings = oa.inspect_case("sph")["plausibility_warnings"]
    assert len(warnings) == 1 and "sphere" in warnings[0] and "no boundary layer" in warnings[0]


def test_template_source_is_rebuilt_when_the_code_changes(runs, monkeypatch, tmp_path):
    monkeypatch.setattr(case_mod, "_CACHE", tmp_path / "cache")
    t = oa.templates.get_template("sphere")
    a = case_mod._built_source(t)
    assert case_mod._built_source(t) == a          # same content: same folder
    original = t.build

    def changed(dest):
        original(dest)
        (dest / "system/extra").write_text("x")
    monkeypatch.setattr(t, "build", changed)
    assert case_mod._built_source(t) != a


@pytest.mark.docker
def test_sphere_end_to_end(runs):
    """Coarse mesh (surface level 2, about 19 000 cells): converges in about 150 iterations,
    Cd within 6 % of the standard drag curve (1.09 at Re = 100)."""
    oa.create_case("sph", "sphere", {"surface_level": 2})
    mesh = oa.generate_mesh("sph")
    assert mesh["ok"], mesh
    assert set(mesh["steps"]) == {"blockMesh", "snappyHexMesh", "checkMesh"}
    assert mesh["patches"]["sphere"] == "wall" and 15000 < mesh["cells"] < 25000
    assert oa.run_solver("sph")["status"] == "completed"
    conv = oa.check_convergence("sph")
    assert conv["converged"] and conv["verdict"].startswith("CONVERGED"), conv["verdict"]
    wake = oa.compute_reattachment("sph")
    assert wake["drag_coefficient"] == pytest.approx(1.09, rel=0.06)
    assert 0.4 < wake["wake_length_over_diameter"] < 1.0
    assert wake["reynolds_number"] == pytest.approx(100)
    files = oa.export_results("sph", ["png"])["files"]
    assert any(f.endswith("velocity_field.png") for f in files)
