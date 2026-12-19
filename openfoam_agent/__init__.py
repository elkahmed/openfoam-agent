"""OpenFOAM tool layer for LLM agents (SJTU ICE7902P, Project 8).

Each public function is one tool: it takes plain arguments, returns plain JSON
data, and raises FoamAgentError with an actionable message when it cannot do
what was asked. The same functions are exposed to agents by the MCP server
(openfoam_agent.server) and used directly by the study scripts.
"""
__version__ = "1.0.0"

from .case import (configure_case, create_case, edit_case_file, inspect_case,  # noqa: E402
                   list_cases, list_templates, read_case_file, restore_from_template,
                   set_boundary_condition, set_parameter)
from .checks import (analyze_residual, check_convergence, check_key_quantities,  # noqa: E402
                     check_mass_balance)
from .errors import FoamAgentError  # noqa: E402
from .history import read as get_run_history  # noqa: E402
from .post import compute_reattachment, export_results  # noqa: E402
from .report import write_report  # noqa: E402
from .run import generate_mesh, run_solver  # noqa: E402

__all__ = [
    "FoamAgentError", "analyze_residual", "check_convergence", "check_key_quantities",
    "check_mass_balance", "compute_reattachment", "configure_case", "create_case",
    "edit_case_file", "export_results", "generate_mesh", "get_run_history", "inspect_case",
    "list_cases", "list_templates", "read_case_file", "restore_from_template", "run_solver",
    "set_boundary_condition", "set_parameter", "write_report",
]
