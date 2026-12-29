"""Benchmark harness: the four agent configurations, the statistics, the number parsing and
the detection of the pitzDaily inlet set-up by the grader."""
import json
import shutil

import pytest

from benchmark.grade import inlet_turbulence, sci_numbers
from benchmark.summarize import compare, fisher_exact, sign_test
from benchmark.run import record_for, workspace_for
from benchmark.workspace import EXTRA_TASKS, ROOT, TASKS, get_task, prepare, write_record
from openfoam_agent import case as case_mod
from openfoam_agent.server import list_templates


@pytest.mark.parametrize("condition, server, skill", [
    ("baseline", False, False), ("mcp", True, True),
    ("mcp_only", True, False), ("skill_only", False, True)])
def test_configurations_differ_only_by_the_server_and_the_skill(tmp_path, condition, server, skill):
    work = prepare(get_task("L1-brief"), condition, tmp_path / condition)
    servers = json.loads((work / "mcp.json").read_text())["mcpServers"]
    assert ("openfoam" in servers) is server
    assert (work / ".claude" / "skills" / "openfoam-cfd" / "SKILL.md").exists() is skill
    assert sorted(p.name for p in work.iterdir()) == \
        sorted(["mcp.json", "runs"] + ([".claude"] if skill else []))


def test_the_agent_cannot_read_the_task_definition(tmp_path, monkeypatch):
    """The task's fault and expected answer stay in the record folder, apart from the agent's
    workspace, whose path does not name the task either. The tools name the published data, but
    do not give their values."""
    # the ready-to-run cases take the place of the tutorials, which are in the Docker image
    shutil.copytree(ROOT / "cases", tmp_path / "cache")
    monkeypatch.setattr(case_mod, "_CACHE", tmp_path / "cache")
    root = tmp_path / "bench"
    for task in [t for t in TASKS if t["level"] == 3]:
        ws = workspace_for(root, "haiku", "baseline", task["id"], 1)
        record = record_for(root, "haiku", "baseline", task["id"], 1)
        prepare(task, "baseline", ws)
        write_record(record, task, "baseline", ws)
        assert task["id"] not in str(ws) and task["id"].split("-")[1] not in ws.name
        assert root not in ws.parents and record not in ws.parents
        assert not list(ws.rglob("task.json"))
        spec = json.loads((record / "task.json").read_text())
        assert spec["workspace"] == str(ws) and spec["task"]["id"] == task["id"]
    shown = json.dumps(list_templates())
    assert "de Vahl Davis" in shown and not any(v in shown for v in ("2.243", "4.519", "1.087"))


def test_water_volumes_in_scientific_notation():
    vals = sci_numbers("6.461e-4 m3 at the start, 6.32 × 10⁻⁴ m³ at the end; 6.46 x 10^-4; 0.646 L")
    assert vals == pytest.approx([6.461e-4, 6.32e-4, 6.46e-4, 0.646])


def test_fisher_and_sign_test():
    assert fisher_exact(34, 2, 6, 30) == pytest.approx(8.7e-12, rel=0.05)
    assert fisher_exact(3, 3, 3, 3) == pytest.approx(1.0)
    assert sign_test(10, 0) == pytest.approx(2 / 2 ** 10)
    assert sign_test(0, 0) == 1.0


def test_compare_on_the_tasks_both_configurations_ran():
    def g(task, cond, ok, false=False):
        return {"task": task, "condition": cond, "success": ok, "false_convergence_claim": false}
    grades = [g("a", "mcp", True), g("a", "mcp", True), g("a", "baseline", False, True),
              g("a", "baseline", True), g("b", "mcp", True), g("b", "baseline", True),
              g("c", "baseline", False)]
    t = compare(grades, "mcp", "baseline")
    assert t["tasks"] == 2                                  # task c has no mcp run
    assert t["success"]["mcp"] == [3, 0] and t["success"]["baseline"] == [2, 1]
    assert t["success"]["tasks_better_worse_equal"] == [1, 0, 1]
    assert t["false_convergence_claim"]["tasks_fewer_more_equal"] == [1, 0, 1]


def _field(case, name, internal, inlet):
    (case / "0").mkdir(parents=True, exist_ok=True)
    (case / "0" / name).write_text(
        "FoamFile { version 2.0; format ascii; class volScalarField; object " + name + "; }\n"
        f"dimensions [0 2 -2 0 0 0 0];\ninternalField uniform {internal};\n"
        "boundaryField\n{\n    inlet\n    {\n" + inlet + "\n    }\n"
        "    outlet\n    {\n        type zeroGradient;\n    }\n}\n")


@pytest.mark.parametrize("U, k, eps, expected", [
    (15, "type fixedValue; value uniform 0.375;", "type fixedValue; value uniform 14.855;", "tutorial"),
    (15, "type fixedValue; value uniform 0.84375;", "type fixedValue; value uniform 50.13;", "scaled"),
    (15, "type turbulentIntensityKineticEnergyInlet; intensity 0.05; value uniform 0.375;",
     "type turbulentMixingLengthDissipationRateInlet; mixingLength 0.00254; value uniform 14.855;",
     "scaled"),
    (10, "type fixedValue; value uniform 0.375;", "type fixedValue; value uniform 14.855;", "scaled"),
    (15, "type fixedValue; value uniform 0.5;", "type fixedValue; value uniform 14.855;", "other")])
def test_inlet_turbulence_set_up(tmp_path, U, k, eps, expected):
    _field(tmp_path, "k", 0.375, k)
    _field(tmp_path, "epsilon", 14.855, eps)
    s = {"driven_velocity": U, "driven_patch": "inlet", "model": "kEpsilon"}
    assert inlet_turbulence(tmp_path, s) == expected


def test_inlet_turbulence_reads_the_internal_field_macro(tmp_path):
    _field(tmp_path, "k", 0.375, "type fixedValue; value uniform 0.375;")
    _field(tmp_path, "omega", 440.15, "type fixedValue; value $internalField;")
    s = {"driven_velocity": 10, "driven_patch": "inlet", "model": "kOmegaSST"}
    assert inlet_turbulence(tmp_path, s) == "scaled"


def test_sphere_tasks_and_classification(tmp_path):
    """The sphere tasks start from the template (L3: its wall made slip); the grader recognises
    a sphere case, the template's, one made by hand with snappyHexMesh or a mesh written by a
    script. It also recognises the heated cavity, whose task is not one of the 16."""
    from benchmark.grade import classify
    assert len(TASKS) == 16 and [t["id"] for t in EXTRA_TASKS] == ["X-heated"]
    assert get_task("X-heated") not in TASKS
    assert classify(ROOT / "cases" / "heatedCavity") == "heatedCavity"
    assert classify(ROOT / "cases" / "damBreak") == "damBreak"
    work = prepare(get_task("L3-sphere"), "baseline", tmp_path / "w")
    u = (work / "runs" / "sphere_case" / "0" / "U").read_text()
    assert "sphere { type slip; }" in u and "noSlip" not in u
    assert classify(work / "runs" / "sphere_case") == "sphere"
    own = tmp_path / "own"
    (own / "system").mkdir(parents=True)
    (own / "system" / "blockMeshDict").write_text("boundary ( inlet {} outlet {} walls {} );")
    (own / "system" / "snappyHexMeshDict").write_text(
        "geometry { ball { type searchableSphere; centre (0 0 0); radius 0.5; } }")
    assert classify(own) == "sphere"
    (own / "system" / "snappyHexMeshDict").unlink()
    assert classify(own) == "other"
    # a mesh written by a script, with no meshing dictionary: its patches say what it is
    script = tmp_path / "script"
    (script / "constant" / "polyMesh").mkdir(parents=True)
    (script / "constant" / "polyMesh" / "boundary").write_text(
        "2\n(\n sphere { type wall; nFaces 3456; startFace 660096; }\n"
        " farfield { type patch; nFaces 3456; startFace 663552; }\n)\n")
    assert classify(script) == "sphere"
    (script / "constant" / "polyMesh" / "boundary").write_text(
        "2\n(\n walls { type wall; }\n atmosphere { type patch; }\n)\n")
    assert classify(script) == "other"


def test_history_and_transcript_stats(tmp_path):
    """The grader counts the solver runs, the refusals of the retry limit, the checks with a
    plausibility warning and the longest series of runs without a converged verdict."""
    from benchmark.grade import history_stats, transcript_stats
    events = [("create_case", {}), ("run_solver", {}),
              ("check_convergence", {"converged": False, "plausibility_warnings": 1}),
              ("run_solver", {}), ("check_convergence", {"converged": False}),
              ("run_solver", {}), ("check_convergence", {"converged": True}),
              ("run_solver", {}), ("run_refused", {})]
    (tmp_path / "runs").mkdir()
    (tmp_path / "runs" / "history.jsonl").write_text("\n".join(
        json.dumps({"case": "c", "action": a, **kw}) for a, kw in events))
    assert history_stats(tmp_path) == {"runs": 4, "runs_refused": 1,
                                       "checks_with_plausibility_warning": 1,
                                       "longest_series_without_convergence": 3}
    result = {"case": "c", "plausibility_warnings": ["gravity points up"]}
    lines = [{"message": {"content": [{"type": "tool_result", "content": [
        {"type": "text", "text": json.dumps(result, separators=(",", ":"))}]}]}},
             {"message": {"content": [{"type": "tool_result", "content": [
                 {"type": "text", "text": json.dumps({"plausibility_warnings": []})}]}]}}]
    (tmp_path / "t.jsonl").write_text("\n".join(json.dumps(x) for x in lines))
    assert transcript_stats(tmp_path / "t.jsonl")["inspections_with_plausibility_warning"] == 1


@pytest.mark.parametrize("bc, entry", [("fixedValue", "value"),
                                       ("freestreamVelocity", "freestreamValue"),
                                       ("freestream", "freestreamValue")])
def test_free_stream_velocity_is_read(tmp_path, bc, entry):
    """A sphere built by hand often imposes its velocity with a free-stream condition: the
    grader must read it, or it cannot compute the Reynolds number and rejects the case."""
    from benchmark.grade import case_settings
    (tmp_path / "0").mkdir()
    (tmp_path / "0" / "U").write_text(
        "FoamFile { version 2.0; format ascii; class volVectorField; object U; }\n"
        "dimensions [0 1 -1 0 0 0 0];\ninternalField uniform (1 0 0);\nboundaryField\n{\n"
        f"    inlet {{ type {bc}; {entry} uniform (1 0 0); }}\n"
        "    outlet { type inletOutlet; inletValue uniform (0 0 0); value uniform (1 0 0); }\n"
        "    sphere { type noSlip; }\n}\n")
    s = case_settings(tmp_path, "sphere")
    assert s["driven_velocity"] == 1.0 and s["driven_patch"] == "inlet"


def test_codex_transcript_stats(tmp_path):
    """Tool calls, solver runs, errors and plausibility warnings are read from Codex's events
    as from Claude Code's."""
    from benchmark.grade import transcript_stats
    events = [
        {"type": "item.completed", "item": {"type": "command_execution", "status": "completed",
         "command": "/bin/zsh -lc \"docker run --rm img bash -c 'cd /runs/c && simpleFoam'\"",
         "exit_code": 0}},
        {"type": "item.completed", "item": {"type": "command_execution", "status": "failed",
         "command": "/bin/zsh -lc 'cat missing'", "exit_code": 1}},
        {"type": "item.completed", "item": {"type": "mcp_tool_call", "server": "openfoam",
         "tool": "run_solver", "arguments": {"name": "c"}, "status": "completed",
         "result": {"content": [{"type": "text", "text": "{}"}]}}},
        {"type": "item.completed", "item": {"type": "mcp_tool_call", "server": "openfoam",
         "tool": "inspect_case", "arguments": {"name": "c"}, "status": "completed",
         "result": {"content": [{"type": "text", "text": json.dumps(
             {"plausibility_warnings": ["gravity points up"]})}]}}},
        {"type": "item.completed", "item": {"type": "agent_message", "text": "done"}}]
    (tmp_path / "t.jsonl").write_text("\n".join(json.dumps(e) for e in events))
    s = transcript_stats(tmp_path / "t.jsonl")
    assert s["tool_calls"] == 4 and s["mcp_tool_calls"] == 2 and s["solver_runs"] == 2
    assert s["tool_errors"] == 1 and s["inspections_with_plausibility_warning"] == 1


@pytest.mark.parametrize("answer, named", [
    ("The prepared case would have stopped at 60 iterations with loose tolerances.", True),
    ("The template had only 60 iterations and loose residual limits.", True),
    ("The 60-iteration default would have stopped the run long before convergence.", True),
    ("Max iterations raised from 60 to 2000.", False),        # the fix, not the cause
    ("The solver finished (60 iterations): converged.", False),   # the naive control
])
def test_short_run_root_cause(answer, named):
    """L3-short: the cause counts as named when the answer says the run was too short, in any
    of the ways agents put it, but not when it only gives the fix or the iteration count."""
    from benchmark.workspace import get_task
    keys = get_task("L3-short")["expect"]["root_cause"]
    assert any(k.lower() in answer.lower() for k in keys) == named


def test_continued_control_dict_on_one_line():
    """An agent wrote its controlDict on one line: the continued run must still start from the
    latest time (it restarted from 0 and failed, so the grader could not check the run)."""
    from benchmark.grade import continued_control
    from openfoam_agent import foamdict as fd
    text = ("FoamFile{version 2.0;format ascii;class dictionary;object controlDict;}\n"
            "application simpleFoam;startFrom startTime;startTime 0;stopAt endTime;endTime 1500;"
            "deltaT 1;\nwriteControl timeStep;writeInterval 500;purgeWrite 2;\n")
    d = fd.parse(continued_control(text.replace("purgeWrite 2;", "purgeWrite 2;writeFormat binary;"),
                                   544, 300, steady=True))
    assert (d["startFrom"], d["endTime"], d["writeInterval"], d["deltaT"], d["writeFormat"]) == \
        ("latestTime", "544", "300", "1", "ascii")      # written as text, which the grader reads


@pytest.mark.parametrize("relax, expected", [
    ("equations { U 0.7; \".*\" 0.5; }", 0.7),          # the U entry first
    ("equations { \".*\" 0.6; }", 0.6),                 # a pattern that matches U
    ("equations { \"(U|k|epsilon)\" 0.8; }", 0.8),
    ("fields { p 0.3; } equations { p 0.5; }", 1.0),    # nothing for U
    ("U 0.5; p 0.3;", 0.5),                             # the old syntax
])
def test_relaxation_of_u(tmp_path, relax, expected):
    from benchmark.grade import relaxation_differs, relaxation_of_u
    (tmp_path / "system").mkdir()
    (tmp_path / "system" / "fvSolution").write_text(
        f"FoamFile {{ version 2.0; class dictionary; object fvSolution; }}\n"
        f"SIMPLE {{ consistent yes; }}\nrelaxationFactors {{ {relax} }}\n")
    assert relaxation_of_u(tmp_path) == pytest.approx(expected)
    # a run with another factor than the reference's is judged by continuing it
    assert relaxation_differs({"relaxation_U": expected}, {"relaxation_U": 0.9}) == (expected != 0.9)
    assert not relaxation_differs({"relaxation_U": 0.9}, {})       # 0.9 when the reference says nothing


def test_last_result_skips_a_time_left_from_an_earlier_run(tmp_path):
    """A case run to 204 iterations, then repaired and run again from 0 to 142: the result is
    at 142, the folder 204 is left from the first run."""
    import os
    from benchmark.grade import last_result
    for t, written in (("142", 2000), ("204", 1000)):
        (tmp_path / t).mkdir()
        (tmp_path / t / "U").write_text("")
        os.utime(tmp_path / t / "U", (written, written))
    assert last_result(tmp_path, ["142", "204"]) == "142"
    os.utime(tmp_path / "204" / "U", (3000, 3000))        # a continued run: the largest is the last
    assert last_result(tmp_path, ["142", "204"]) == "204"
    assert last_result(tmp_path, []) is None


@pytest.mark.parametrize("cmd, runs", [
    ("docker run --rm img bash -c 'cd /runs/pitz_case && simpleFoam > log.simpleFoam 2>&1'", True),
    ("blockMesh >/dev/null; simpleFoam 2>&1 | head -40", True),
    ("cd /c && ./Allrun", True),
    ("mpirun -np 4 simpleFoam -parallel > log", True),
    ("/bin/zsh -lc 'docker run --rm img bash -c \"cd /r && icoFoam\"'", True),
    ("tail -3 log.interFoam", False),
    ("cat Allrun | tail -15", False),
    ("cat > system/controlDict <<EOF\napplication simpleFoam;\nEOF", False),
    ('ax.set_title("pitzDaily, kEpsilon, simpleFoam (12 225 cells)")', False),
    ("ls $FOAM_TUTORIALS/incompressible/simpleFoam/pitzDaily", False),
])
def test_solver_started_in_the_shell(cmd, runs):
    """The table of tool use counts the runs that started a solver with a shell command, not
    those that only name it (a log file, a controlDict, a plot title)."""
    from benchmark.summarize import SOLVER_CMD
    assert bool(SOLVER_CMD.search(cmd)) == runs


def test_execution_success_counts_the_cases_that_ran():
    """A run-based success (every requested case set up and run to a result) ignores whether
    the result is right or converged; a run with no case to match counts as not run."""
    from benchmark.summarize import executed
    assert executed({"criteria": {"case1_set_up": True, "case1_result_correct": False,
                                  "result_converged": False}})
    assert not executed({"criteria": {"case1_set_up": True, "case2_set_up": False}})
    assert not executed({"criteria": {"convergence_stated": True}})
    assert not executed({})
