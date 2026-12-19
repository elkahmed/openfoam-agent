"""Parser and editor for OpenFOAM dictionaries (no Docker needed)."""
import pytest

from openfoam_agent import foamdict as fd
from openfoam_agent.errors import FoamSyntaxError

FV_SOLUTION = """
FoamFile { version 2.0; format ascii; class dictionary; object fvSolution; }
// a comment
solvers
{
    p { solver GAMG; tolerance 1e-06; relTol 0.1; smoother GaussSeidel; }
    "(U|k|epsilon|omega|f|v2)"
    {
        solver smoothSolver;
        tolerance 1e-05;
        relTol 0.1;
    }
}
SIMPLE
{
    nNonOrthogonalCorrectors 0;
    consistent yes;
    residualControl
    {
        p 1e-2;
        U 1e-3;
        "(k|epsilon|omega|f|v2)" 1e-3;
    }
}
relaxationFactors { equations { U 0.9; ".*" 0.9; } }
/* block
   comment */
"""

U_FIELD = """
FoamFile { version 2.0; format ascii; class volVectorField; object U; }
dimensions [0 1 -1 0 0 0 0];
internalField uniform (0 0 0);
boundaryField
{
    inlet { type fixedValue; value uniform (10 0 0); }
    outlet { type zeroGradient; }
    upperWall { type noSlip; }
    lowerWall { type noSlip; }
    frontAndBack { type empty; }
}
"""


def test_parse_nested_and_regex_keys():
    d = fd.parse(FV_SOLUTION)
    assert fd.get(d, "solvers/p/solver") == "GAMG"
    assert fd.get(d, "SIMPLE/consistent") == "yes"
    assert fd.get(d, "SIMPLE/residualControl/p") == "1e-2"
    # regex keys match field names the way OpenFOAM does
    assert fd.get(d, "solvers/k/solver") == "smoothSolver"
    assert fd.get(d, "SIMPLE/residualControl/epsilon") == "1e-3"
    assert fd.get(d, "relaxationFactors/equations/k") == "0.9"
    assert fd.get(d, "SIMPLE/missing", "default") == "default"


def test_tokenizer_keeps_scheme_names():
    d = fd.parse("divSchemes { default none; div(phi,U) bounded Gauss linearUpwind grad(U); }")
    assert fd.get(d, "divSchemes/div(phi,U)") == "bounded Gauss linearUpwind grad(U)"


def test_set_entry_changes_only_the_value():
    text = fd.set_entry(FV_SOLUTION, "SIMPLE/residualControl/p", "1e-3")
    assert fd.get(fd.parse(text), "SIMPLE/residualControl/p") == "1e-3"
    # everything else is byte-identical
    assert text.replace("p 1e-3;", "p 1e-2;") == FV_SOLUTION


def test_set_entry_inserts_missing_entry():
    text = fd.set_entry(FV_SOLUTION, "SIMPLE/momentumPredictor", "no")
    d = fd.parse(text)
    assert fd.get(d, "SIMPLE/momentumPredictor") == "no"
    assert fd.get(d, "SIMPLE/consistent") == "yes"


def test_set_dict_replaces_boundary_condition():
    text = fd.set_dict(U_FIELD, "boundaryField/inlet", {"type": "fixedValue", "value": "uniform (15 0 0)"})
    d = fd.parse(text)
    assert fd.get(d, "boundaryField/inlet/value") == "uniform (15 0 0)"
    assert fd.parse_uniform(fd.get(d, "boundaryField/inlet/value")) == [15.0, 0.0, 0.0]
    assert fd.get(d, "boundaryField/outlet/type") == "zeroGradient"


def test_remove_entry():
    text = fd.remove_entry(U_FIELD, "boundaryField/outlet")
    d = fd.parse(text)
    assert "outlet" not in fd.get(d, "boundaryField")
    assert "inlet" in fd.get(d, "boundaryField")


@pytest.mark.parametrize("bad", [
    "SIMPLE { consistent yes; ",           # missing closing brace
    "SIMPLE { consistent yes } }",          # extra brace / missing semicolon
])
def test_syntax_errors_are_reported(bad):
    with pytest.raises(FoamSyntaxError):
        fd.parse(bad)


def test_values():
    assert fd.to_float("1e-3") == pytest.approx(1e-3)
    assert fd.to_float("uniform 0.375") is None or fd.to_float("uniform 0.375") == pytest.approx(0.375)
    assert fd.parse_uniform("uniform 14.855") == pytest.approx(14.855)
    assert fd.format_vector([15, 0, 0]) == "(15 0 0)"


def test_regex_keys_are_edited_in_place_quoted_or_not():
    for path in ('relaxationFactors/equations/".*"', "relaxationFactors/equations/.*"):
        text = fd.set_entry(FV_SOLUTION, path, "0.7")
        assert text.count('".*"') == 1
        assert fd.get(fd.parse(text), path) == "0.7"
        assert fd.get(fd.parse(text), "relaxationFactors/equations/U") == "0.9"
    text = fd.set_entry(FV_SOLUTION, 'SIMPLE/residualControl/"(k|epsilon|omega|f|v2)"', "1e-4")
    assert text.count("(k|epsilon|omega|f|v2)") == 1      # edited in place, no duplicate
    assert fd.get(fd.parse(text), "SIMPLE/residualControl/k") == "1e-4"
