"""The MCP server: tool list and error messages, through a real MCP client (no Docker needed)."""
import asyncio

from mcp import Client

from openfoam_agent.server import mcp

EXPECTED = {"list_templates", "create_case", "list_cases", "inspect_case", "configure_case",
            "set_boundary_condition", "set_parameter", "read_case_file", "edit_case_file",
            "restore_from_template", "generate_mesh", "run_solver", "analyze_residual",
            "check_mass_balance", "check_key_quantities", "check_convergence",
            "compute_reattachment", "export_results", "write_report", "get_run_history"}


def _run(coro):
    return asyncio.run(coro)


def test_tools_are_listed_with_descriptions(runs):
    async def go():
        async with Client(mcp) as c:
            return (await c.list_tools()).tools
    tools = _run(go())
    assert {t.name for t in tools} == EXPECTED
    for t in tools:
        assert t.description and len(t.description) > 40, t.name


def test_errors_reach_the_agent_with_their_message(runs):
    async def go():
        async with Client(mcp) as c:
            a = await c.call_tool("inspect_case", {"name": "missing_case"})
            b = await c.call_tool("create_case", {"name": "x", "template": "nope"})
            d = await c.call_tool("list_templates", {})
            return a, b, d
    a, b, d = _run(go())
    assert a.is_error and "does not exist" in a.content[0].text
    assert b.is_error and "unknown template" in b.content[0].text
    assert not d.is_error and "pitzDaily" in d.content[0].text
