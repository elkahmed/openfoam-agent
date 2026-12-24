"""Bounded retries: run_solver refuses a case that was run MAX_ATTEMPTS times without a
converged result. The history is written by hand, so no Docker is needed: the refusal comes
before anything runs."""
import asyncio

import pytest
from mcp import Client

from openfoam_agent import config, history, run
from openfoam_agent.errors import FoamAgentError, FoamTimeoutError
from openfoam_agent.server import mcp


def _failed_runs(case, n):
    for _ in range(n):
        history.record(case, "run_solver", status="completed")
        history.record(case, "check_convergence", converged=False)


def test_attempts_are_counted_since_creation_or_convergence(runs):
    (runs / "c").mkdir()
    history.record("c", "create_case", template="cavity")
    history.record("c", "run_solver", status="crashed")
    history.record("c", "run_solver", status="completed")      # rerun without a check
    assert run.attempts_without_convergence("c") == 2
    history.record("c", "check_convergence", converged=True)
    assert run.attempts_without_convergence("c") == 0
    _failed_runs("c", 1)
    history.record("c", "create_case", template="cavity")      # recreated: a fresh start
    assert run.attempts_without_convergence("c") == 0


def test_run_is_refused_after_the_last_attempt(runs):
    (runs / "c").mkdir()
    _failed_runs("c", config.MAX_ATTEMPTS - 1)
    with pytest.raises(FoamAgentError, match="no mesh"):       # still allowed: goes on
        run.run_solver("c")
    _failed_runs("c", 1)
    with pytest.raises(FoamAgentError, match=f"already run {config.MAX_ATTEMPTS} times"):
        run.run_solver("c")
    assert history.read("c", last=1)[0]["action"] == "run_refused"
    with pytest.raises(FoamAgentError, match="no mesh"):       # scripts may lift the limit
        run.run_solver("c", max_attempts=None)
    history.record("c", "check_convergence", converged=True)   # a converged run resets it
    with pytest.raises(FoamAgentError, match="no mesh"):
        run.run_solver("c")


def test_the_agent_cannot_lift_the_limit(runs):
    (runs / "c").mkdir()
    _failed_runs("c", config.MAX_ATTEMPTS)

    async def go():
        async with Client(mcp) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            result = await client.call_tool("run_solver", {"name": "c"})
            return tools["run_solver"], result
    tool, result = asyncio.run(go())
    assert set(tool.input_schema["properties"]) == {"name"}
    assert f"{config.MAX_ATTEMPTS} times" in tool.description
    assert result.is_error and "run refused" in result.content[0].text


def test_a_run_stopped_by_the_time_limit_counts_as_an_attempt(runs, monkeypatch):
    case = runs / "c"
    (case / "constant" / "polyMesh").mkdir(parents=True)
    (case / "constant" / "polyMesh" / "faces").touch()
    (case / "system").mkdir()
    (case / "system" / "controlDict").write_text("application simpleFoam;\nstartTime 0;\n")

    def too_long(*args, **kwargs):
        raise FoamTimeoutError("command timed out")
    monkeypatch.setattr(run.docker, "run", too_long)
    with pytest.raises(FoamAgentError, match="simpleFoam was stopped after 5 s"):
        run.run_solver("c", timeout_s=5)
    assert run.attempts_without_convergence("c") == 1
    assert history.read("c", last=1)[0]["status"] == "timeout"
