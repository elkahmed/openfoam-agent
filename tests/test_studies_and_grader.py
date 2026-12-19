"""Helpers of the studies (grid convergence index) and of the benchmark grader."""
import pytest

from benchmark.grade import convergence_claim, numbers, reported
from studies.make_figures import gci


def test_gci_recovers_a_second_order_solution():
    # phi = 1 + 0.1 h^2 on meshes with h = 1, 2, 4 (2D: 4 times fewer cells each time)
    g = gci([1.1, 1.4, 2.6], [1600, 400, 100])
    assert g["convergence"] == "monotonic"
    assert g["order"] == pytest.approx(2.0, abs=1e-6)
    assert g["extrapolated"] == pytest.approx(1.0, abs=1e-9)
    assert g["gci_fine"] == pytest.approx(1.25 * (0.3 / 1.1) / 3, rel=1e-9)


def test_gci_refuses_divergent_sequences():
    g = gci([0.085, 0.097, 0.108], [48900, 24170, 12225])   # C_p of the mesh study
    assert g["convergence"] == "divergent" and "extrapolated" not in g


@pytest.mark.parametrize("answer, claim", [
    ("x_r = 7.02 h.\nConverged: yes", True),
    ("The first run did not converge; after the fix it converged.\nConverged: yes", True),
    ("Residuals are low.\n**Converged:** no", False),
    ("The solution has not converged.", False),
    ("The run converged after 373 iterations.", True),
    ("Here are the results.", None),
])
def test_convergence_claim(answer, claim):
    assert convergence_claim(answer) is claim


def test_reported_reattachment_in_any_unit():
    assert reported("x_r = 178 mm", 7.02)          # 7.02 x 25.4 mm = 178.3 mm
    assert reported("x_r/h = 7.0", 7.02)
    assert reported("x_r = 0.1783 m", 7.02)
    assert not reported("x_r/h = 6.5", 7.02)
    assert numbers("dp = -5,39 m2/s2 at 1e-4") == [-5.39, 1e-4]   # unit exponents are not numbers
