"""Log and monitor readers, on real OpenFOAM logs stored in tests/data (no Docker needed)."""
import numpy as np

from openfoam_agent.checks import read_probes
from openfoam_agent.logs import parse_checkmesh, parse_solver_log


def test_simplefoam_log(data_dir):
    log = parse_solver_log(data_dir / "log.simpleFoam.pitzDaily_U15")
    assert log.solver == "simpleFoam"
    assert log.end_reached
    assert log.converged_message and "converged in" in log.converged_message
    assert log.converged_iterations == len(log.times)
    assert {"Ux", "Uy", "p", "k", "epsilon"} <= set(log.residuals)
    # residual series are aligned with the iterations
    assert len(log.residuals["p"]) == len(log.times)
    assert log.residuals["p"][0][1] > log.residuals["p"][-1][1]
    assert log.continuity and len(log.continuity) == len(log.times)
    assert not log.fatal_errors
    assert not log.nan_detected
    # "trapFpe: Floating point exception trapping enabled" in the banner is not an FPE
    assert not log.floating_point_exception
    assert log.execution_time_s is not None and log.execution_time_s > 0


def test_crashed_log():
    text = """
Starting time loop

Time = 1

smoothSolver:  Solving for Ux, Initial residual = 1, Final residual = 0.01, No Iterations 2
GAMG:  Solving for p, Initial residual = nan, Final residual = nan, No Iterations 1000
#0  Foam::error::printStack(Foam::Ostream&) at ??:?
#1  Foam::sigFpe::sigHandler(int) at ??:?
Floating point exception (core dumped)
"""
    log = parse_solver_log(text)
    assert log.nan_detected
    assert log.floating_point_exception
    assert not log.end_reached


def test_fatal_error_is_extracted():
    text = """
--> FOAM FATAL IO ERROR: (openfoam-2406)
Cannot find patchField entry for inlet

file: 0/U.boundaryField at line 26.
"""
    log = parse_solver_log(text)
    assert log.fatal_errors and "Cannot find patchField entry for inlet" in log.fatal_errors[0]


def test_checkmesh(data_dir):
    m = parse_checkmesh((data_dir / "log.checkMesh.pitzDaily").read_text())
    assert m["mesh_ok"]
    assert m["cells"] == 12225
    assert 0 < m["max_non_orthogonality"] < 10
    assert m["max_skewness"] < 1
    assert m["n_failed_checks"] == 0


def test_probes(tmp_path):
    base = tmp_path / "postProcessing" / "probes"
    base.mkdir(parents=True)
    assert read_probes(tmp_path) == (None, None)       # the solver stopped before writing any
    (base / "0").mkdir()
    (base / "0" / "U").write_text("# Probe 0 (0.05 0.05 0.005)\n0.1  (0.1 0 0)\n0.2  (0.2 0.1 0)\n")
    t, values = read_probes(tmp_path)
    np.testing.assert_allclose(t, [0.1, 0.2])
    np.testing.assert_allclose(values[:, 0, :], [[0.1, 0, 0], [0.2, 0.1, 0]])
