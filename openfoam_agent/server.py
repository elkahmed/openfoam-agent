"""MCP server: gives any MCP-capable agent (Claude Code, Codex, Gemini CLI, ...) the
OpenFOAM tools of this package.

Run it with `python -m openfoam_agent.server` (stdio transport). Cases are created
under $OPENFOAM_AGENT_RUNS (default: ./runs).
"""
from __future__ import annotations

import functools
import logging
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import case, checks, history, post, report, run
from .config import MASS_IMBALANCE_MAX_PCT, KEY_QUANTITY_REL_TOL, MAX_ATTEMPTS
from .errors import FoamAgentError

log = logging.getLogger("openfoam_agent")

INSTRUCTIONS = f"""OpenFOAM v2406 simulation tools (cases run in Docker).
Workflow: list_templates -> create_case (with parameters) -> inspect_case -> generate_mesh ->
run_solver -> check_convergence -> compute_reattachment / export_results -> write_report.
A run that completes is NOT necessarily converged: always call check_convergence. It checks
residuals, mass conservation (imbalance <= {MASS_IMBALANCE_MAX_PCT} %) and that the key
quantity changes by less than {KEY_QUANTITY_REL_TOL:.0%} at the end of the run. Verdicts:
CONVERGED; CONVERGED WITH WARNINGS (residuals above tolerance but the solution no longer
changes, or a physical setting that differs from the template, such as the direction of
gravity: report the results with the warning, and say whether the setting is intended);
NOT CONVERGED (do not report as valid: apply the advice of the failed checks, e.g. a tighter
residual_tolerance or more iterations, and run again). Use these tools rather than shell
commands to edit, mesh and run cases.
If a step fails: read the error, inspect_case (its problems_found and plausibility_warnings),
fix the case (configure_case, set_boundary_condition, set_parameter, edit_case_file,
restore_from_template) and run again. A case may be run at most {MAX_ATTEMPTS} times without a
converged result: run_solver then refuses, and you must report what you tried. Never report
results of a run that did not converge as valid."""

mcp = MCPServer("openfoam", instructions=INSTRUCTIONS)


def tool(fn):
    """Register fn as an MCP tool whose errors reach the agent with their message.

    The SDK hides the text of unexpected exceptions from the client; here every error is
    turned into a ToolError so that the agent can read what went wrong and fix it."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except FoamAgentError as exc:
            raise ToolError(str(exc)) from None
        except ToolError:
            raise
        except Exception as exc:  # a bug in the tool: still tell the agent what happened
            log.exception("tool %s crashed", fn.__name__)
            raise ToolError(f"unexpected {type(exc).__name__}: {exc}") from None
    return mcp.tool()(wrapper)


@tool
def list_templates() -> dict:
    """List the case templates (pitzDaily, cavity, damBreak, sphere, heatedCavity) with their
    solver, physics, and the parameters that configure_case accepts (units, defaults, allowed
    ranges)."""
    return case.list_templates()


@tool
def create_case(name: str, template: str, parameters: dict[str, Any] | None = None,
                overwrite: bool = False) -> dict:
    """Create a new case folder from a template and optionally set parameters, e.g.
    create_case("pitz_U15", "pitzDaily", {"inlet_velocity": 15}). Use a new name for each
    variant of a study. overwrite=true replaces an existing case of the same name."""
    return case.create_case(name, template, parameters, overwrite)


@tool
def list_cases() -> list:
    """List existing cases with their template, mesh status and last action."""
    return case.list_cases()


@tool
def inspect_case(name: str) -> dict:
    """Read a case: files, solver, parameters (with derived Reynolds number), boundary
    conditions per field and patch, mesh, numerics, problems_found (syntax errors, missing
    files, patch-name mismatches...) and plausibility_warnings (physical settings that differ
    from the template: gravity, inflow direction, fluid properties, role of the velocity and
    pressure condition of each patch), without running anything."""
    return case.inspect_case(name)


@tool
def configure_case(name: str, parameters: dict[str, Any]) -> dict:
    """Set template parameters, e.g. {"inlet_velocity": 15, "turbulence_model": "kOmegaSST"}.
    Returns each file change (old -> new). See list_templates for the allowed parameters."""
    return case.configure_case(name, parameters)


@tool
def set_boundary_condition(name: str, field: str, patch: str, type: str,
                           value: Any = None, extra: dict[str, Any] | None = None) -> dict:
    """Replace the boundary condition of one patch in 0/<field>, e.g. field="U",
    patch="inlet", type="fixedValue", value=[15, 0, 0]. Numbers become 'uniform x', lists
    'uniform (x y z)'; strings are written as given. `extra` adds entries (e.g. intensity)."""
    return case.set_boundary_condition(name, field, patch, type, value, extra)


@tool
def set_parameter(name: str, file: str, entry: str, value: str) -> dict:
    """Set any entry of an OpenFOAM dictionary file, e.g. file="system/controlDict",
    entry="endTime", value="1000"; nested entries use '/', e.g. entry=
    "relaxationFactors/equations/U". The rest of the file is kept unchanged."""
    return case.set_parameter(name, file, entry, value)


@tool
def read_case_file(name: str, file: str, tail_lines: int | None = None) -> dict:
    """Read a file of the case (e.g. "system/fvSolution" or "log.simpleFoam");
    tail_lines returns only the last lines (useful for logs)."""
    return case.read_case_file(name, file, tail_lines)


@tool
def edit_case_file(name: str, file: str, old_text: str, new_text: str) -> dict:
    """Replace one exact occurrence of old_text by new_text in a case file (for fixes that
    the other tools cannot express, such as a syntax error)."""
    return case.edit_case_file(name, file, old_text, new_text)


@tool
def restore_from_template(name: str, file: str) -> dict:
    """Copy a file (e.g. "0/epsilon") back from the case's template, for example when it
    was deleted or damaged."""
    return case.restore_from_template(name, file)


@tool
def generate_mesh(name: str) -> dict:
    """Generate the mesh (blockMesh; setFields for damBreak; snappyHexMesh for sphere) and
    check it (checkMesh).
    Returns cells, quality metrics, patches, and the errors if a step failed."""
    return run.generate_mesh(name)


@tool
def run_solver(name: str) -> dict:
    """Run the solver of the case (controlDict 'application'); previous results are removed.
    Returns status (completed / crashed), fatal errors and the end of the log when it fails, and
    the attempt number. Completed does not mean converged: call check_convergence next.
    Retries are bounded: a case that has been run 3 times without a converged result is
    not run again."""
    return run.run_solver(name)


@tool
def analyze_residual(name: str) -> dict:
    """Residuals of the last run: final value vs tolerance per field, orders of magnitude
    dropped, trend at the end (decreasing / flat / increasing), Courant number, continuity
    errors, bounding warnings."""
    return checks.analyze_residual(name)


@tool
def check_mass_balance(name: str) -> dict:
    """Mass conservation: inflow vs outflow through the open patches at the latest time
    (closed domains: continuity errors; damBreak: water balance, counting the water that leaves
    through the open top)."""
    return checks.check_mass_balance(name)


@tool
def check_key_quantities(name: str) -> dict:
    """Whether the monitored key quantity (pitzDaily: inlet-outlet pressure difference; cavity:
    velocity at the centre; sphere: drag coefficient; heatedCavity: average Nusselt number of the
    hot wall) still changes at the end of the run."""
    return checks.check_key_quantities(name)


@tool
def check_convergence(name: str) -> dict:
    """Overall verdict before any report: solver finished cleanly, residuals, mass
    conservation, key quantity stable (and Courant number for transient runs, heat conservation
    for heatedCavity). Each failed check comes with advice on what to change. Physical settings
    that differ from the template (plausibility) are reported as warnings."""
    return checks.check_convergence(name)


@tool
def compute_reattachment(name: str) -> dict:
    """pitzDaily: reattachment length x_r of the recirculation zone behind the step (sign
    change of the wall shear stress on the lower wall), in m and in step heights.
    sphere: length of the wake behind the sphere (where the velocity on the axis turns forward
    again), in m and in diameters, with the drag coefficient and the Reynolds number."""
    return post.compute_reattachment(name)


@tool
def export_results(name: str, formats: list[str] | None = None) -> dict:
    """Export results to <case>/results: "png" (velocity and pressure fields, residuals,
    key quantity), "csv" (fields, residuals, monitors, velocity profiles), "vtk" (ParaView)."""
    return post.export_results(name, formats or ["png", "csv"])


@tool
def write_report(name: str, request: str | None = None, conclusions: str | None = None) -> dict:
    """Write <case>/results/report.md: settings and sources, results and figures, convergence
    and conservation checks, limitations. Pass the user's request and your conclusions."""
    return report.write_report(name, request, conclusions)


@tool
def get_run_history(name: str | None = None, last: int = 30) -> list:
    """What was done so far (case creation, changes, runs, check verdicts), newest last."""
    return history.read(name, last)


def main() -> None:
    mcp.run("stdio")


if __name__ == "__main__":
    main()
