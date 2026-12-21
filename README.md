# OpenFOAM Agent: an LLM agent that runs and checks OpenFOAM simulations

SJTU-SPEIT ICE7902P (Advanced ICT Project 2), Project 8 "LLM Agent-Based System for Automated
CFD Simulation with OpenFOAM", supervised by Prof. Helin Gong.

Team: Ahmed EL KHOULY, Alexandre Fakhfakh, Johan Coulon, Yanis Rabia.

From one request in natural language, for example

> Use the pitzDaily case. Set the inlet velocity to 15 m/s. Run a steady-state simulation.
> Output velocity and pressure fields, and assess convergence.

a general-purpose agent (Claude Code) prepares the case, meshes it, runs OpenFOAM, checks
that the result is really converged, recovers from errors and writes a report. We follow
track B of the brief: an existing agent, plus what we built for it:

- an **MCP server** (`openfoam_agent/`) with 20 OpenFOAM tools that run OpenFOAM v2406 in
  Docker and return structured results, including the convergence checks, a check of the
  physical settings and a limit on retries;
- a **Skill** (`.claude/skills/openfoam-cfd/SKILL.md`): the CFD workflow, a failure playbook
  and the reporting rules;
- **CFD studies and validation** (`studies/`, `validation/`): what a converged result is on
  these cases, checked against reference data;
- a **benchmark** (`benchmark/`): 16 tasks on the brief's three levels and the four cases, an
  automatic grader and a scripted "oracle" solution that validates the tasks and the grader;
- the four **OpenFOAM cases** ready to run without the agent (`cases/`).

With the MCP server and Skill, Claude Code (Haiku 5.5) fully solves 40 of 42 benchmark runs
against 12 of 42 without them, and never claims a convergence that is not there (27 of 42
runs without them). An ablation shows where the gain comes from: the MCP server alone solves
37 of 42 runs, the Skill alone 22 of 42 ([first experiment](#first-experiment-claude-haiku-55-168-runs)).
A final experiment on all 16 tasks repeats it with two models: Haiku 46 of 48 runs solved with
the tools against 17 alone, Sonnet 5.5 44 against 22. OpenAI's Codex, tried as a second agent,
checks convergence by itself and gains nothing from the tools
([final experiment](#final-experiment-two-models-and-a-second-agent-224-runs)).

![Architecture](results/figures/architecture.png)

## Contents

- [Quick start](#quick-start)
- [The MCP server](#the-mcp-server)
- [When is a result converged?](#when-is-a-result-converged)
- [The Skill](#the-skill)
- [CFD studies and validation](#cfd-studies-and-validation)
- [Benchmark](#benchmark)
- [Tests](#tests)
- [Repository layout](#repository-layout)
- [Reproducibility](#reproducibility)
- [Limitations and next steps](#limitations-and-next-steps)
- [Team](#team)
- [References](#references)

## Quick start

Requirements: Docker (Docker Desktop on macOS), Python 3.11+, and
[Claude Code](https://claude.com/claude-code) for the agent itself.

```bash
make setup        # .venv with the package and its pinned dependencies
make image        # docker pull opencfd/openfoam-default:2406 (about 1 GB)
make test         # 74 tests; the Docker ones are skipped when Docker is not running
claude            # in this folder: approve the "openfoam" MCP server once (.mcp.json)
```

Then ask Claude Code, in this folder, for a simulation, e.g. the request at the top of this
page. Cases are written to `runs/<case>/`; each case gets `results/` (figures, CSV) and a
`results/report.md`.

The tools can also be used without an agent, from Python:

```python
import openfoam_agent as oa
oa.create_case("pitz_U15", "pitzDaily", {"inlet_velocity": 15, "residual_tolerance": 1e-4})
oa.generate_mesh("pitz_U15")
oa.run_solver("pitz_U15")
print(oa.check_convergence("pitz_U15")["verdict"])     # CONVERGED: all checks passed
print(oa.compute_reattachment("pitz_U15"))             # x_r = 0.180 m = 7.08 h
oa.export_results("pitz_U15", ["png", "csv"])
oa.write_report("pitz_U15", request="...", conclusions="...")
```

## The MCP server

`python -m openfoam_agent.server` serves the tools over stdio (MCP Python SDK 2.4). Every tool
returns JSON; errors come back as readable messages with advice (a wrong patch name, a
missing file, a syntax error with its line), so the agent can fix them.

| Brief's tool | Our tools |
|---|---|
| inspect_case | `list_templates`, `list_cases`, `inspect_case` (finds problems before any run: syntax errors, missing files, patch-name mismatches; warns about physical settings that differ from the template), `read_case_file` |
| modify_case | `create_case`, `configure_case` (template parameters with units and ranges), `set_boundary_condition`, `set_parameter`, `edit_case_file`, `restore_from_template` |
| generate_mesh | `generate_mesh` (blockMesh, setFields for damBreak, then checkMesh) |
| run_solver | `run_solver` (the controlDict application, in Docker, with a log; at most 3 runs of a case without a converged result) |
| analyze_log | `analyze_residual`, `check_mass_balance`, `check_key_quantities`, `check_convergence` |
| postprocess | `compute_reattachment`, `export_results` (PNG, CSV, VTK), `write_report`, `get_run_history` |

Full list with arguments: [results/tables/mcp_tools.md](results/tables/mcp_tools.md).

**Bounded retries.** `run_solver` refuses to run a case that has been run 3 times without a
converged result, counted since the case was created or since its last CONVERGED verdict. It
then tells the agent to stop and report what it tried. The limit is in the code, so the agent
cannot skip it: the tool has no argument to lift it, and a fourth run needs a new case, which
the run history shows. In the experiment, run before the limit existed, the 83 runs that used
the MCP server ran 112 cases. None was run more than 3 times in a row without a converged
result, and 9 converged on the third run: the limit would have stopped none of them.

Four case templates: three copied from the OpenFOAM v2406 tutorials, and a 3D sphere written
from scratch (no tutorial has this geometry):

| Template | Solver | Physics | Parameters |
|---|---|---|---|
| `pitzDaily` | simpleFoam (SIMPLE) | steady, incompressible, turbulent (RANS): backward-facing step | inlet velocity, turbulence model (kEpsilon, realizableKE, RNGkEpsilon, kOmegaSST, kOmega), nu, mesh refinement, inlet turbulence, residual tolerance, relaxation factor, max iterations |
| `cavity` | icoFoam (PISO) | transient, incompressible, laminar: lid-driven cavity | lid velocity, nu, end time, time step, write interval, cells per direction |
| `damBreak` | interFoam (PIMPLE, VOF) | transient, two-phase (water/air): collapsing water column | end time, max Courant number, mesh refinement |
| `sphere` | simpleFoam (SIMPLEC) | steady, incompressible, laminar, 3D: flow past a sphere, mesh by snappyHexMesh | inlet velocity, nu, surface refinement level, residual tolerance, relaxation factor, max iterations |

The equations: pitzDaily solves the steady Reynolds-averaged Navier-Stokes equations
(continuity and momentum) with a two-equation turbulence model; cavity solves the unsteady
laminar Navier-Stokes equations; damBreak adds the transport of the water volume fraction;
the sphere solves the steady laminar Navier-Stokes equations in 3D, on a mesh that
snappyHexMesh cuts around the sphere, and reports its drag coefficient and the length of its
wake. There is no energy equation in any template.

## When is a result converged?

"Completion is not convergence" (brief, p. 8). `check_convergence` gives one of three
verdicts from four groups of checks:

1. **Clean finish**: no fatal error, no NaN, end reached.
2. **Residuals** (steady runs): every initial residual below its tolerance. Transient runs:
   end time reached and Courant number below its limit (1, or 1.5 x maxCo with an adaptive
   time step).
3. **Mass conservation**: inflow vs outflow within 0.1 % (open domains); continuity errors
   below 1e-5 at the end of the run (closed cavity); water balance within 0.1 %, counting the
   water that leaves through the open top (damBreak).
4. **Key quantity stable**: relative change of at most 1 % over the last 10 % of the run
   (pitzDaily: inlet-outlet pressure difference; cavity: velocity at the centre; sphere: drag
   coefficient).

| Verdict | Meaning |
|---|---|
| CONVERGED | every check passes |
| CONVERGED WITH WARNINGS | residuals stay above the tolerance but dropped by at least 2 orders of magnitude, while the key quantity and the mass balance show that the solution no longer changes; or a physical setting differs from the template (below) |
| NOT CONVERGED | any other failure: the results must not be reported as valid |

**Physical plausibility.** The four groups of checks judge the numerics only. `inspect_case`
and `check_convergence` also compare the physical settings of the case with those of its
template:
- the direction of gravity, within 45°, and its magnitude, within 5 %;
- the inlet velocity, which must point into the domain;
- the viscosities and densities, which must be positive, with the water denser than the air;
- the role of the condition on each patch: a wall must stop the flow (no slip), an inlet must
  impose a velocity, an outlet must let the flow out, and the pressure must be fixed where the
  template fixes it. A wall made slip, for instance, is flagged with what it changes ("the wall
  no longer slows the flow, so there is no boundary layer").

A difference gives a warning, not a failure: CONVERGED becomes CONVERGED WITH WARNINGS, and the
agent must say whether the setting is intended. This check came after the experiment. It flags
the reversed gravity of task L3-dambreak, which every convergence check passes.

## The Skill

[`.claude/skills/openfoam-cfd/SKILL.md`](.claude/skills/openfoam-cfd/SKILL.md) tells the agent
how to work: compute the Reynolds number first; create, inspect, mesh, run, then
`check_convergence` before any report; a failure playbook (patch typo, missing file, syntax
error, unknown model, Courant number, loose tolerances, run too short, oscillating SIMPLE
iterations, mass imbalance); at most three attempts per problem (enforced by `run_solver`);
physical sanity checks; and
reporting rules (never present a NOT CONVERGED run as valid, give settings and their source,
evidence of convergence and limitations).

## CFD studies and validation

`make studies` runs every case below (`studies/run_studies.py`, 32 cases, about an hour with 6
in parallel) and `make figures` draws the figures and tables (`studies/make_figures.py`) in
`results/figures` (PNG and PDF) and `results/tables` (CSV, Markdown and LaTeX).

### Completion is not convergence

With the tutorial's tolerance (1e-3), simpleFoam stops after about 285 iterations and reports
convergence, while the pressure difference is still oscillating: it changes by 5 to 7 % over
the last 10 % of the iterations. With 1e-4 the change falls below 0.5 % after about 375
iterations; 1e-5 is never reached (residual plateau) and changes the results by less than
0.3 %.

![Tolerance study](results/figures/tolerance_study.png)

| U (m/s) | tolerance | iterations | change of p_in - p_out, last 10 % | x_r / h | verdict |
|---|---|---:|---:|---:|---|
| 10 | 1e-3 | 283 | 4.9 % | 6.94 | NOT CONVERGED |
| 10 | 1e-4 | 373 | 0.17 % | 7.02 | CONVERGED |
| 10 | 1e-5 | 5000 | 0.007 % | 7.02 | CONVERGED WITH WARNINGS |
| 15 | 1e-3 | 289 | 7.0 % | 7.02 | NOT CONVERGED |
| 15 | 1e-4 | 377 | 0.40 % | 7.08 | CONVERGED |
| 15 | 1e-5 | 5000 | 0.003 % | 7.08 | CONVERGED WITH WARNINGS |

Our own prototype (November 2026) reported the 1e-3 runs as converged. The tools now use 1e-4
for pitzDaily studies, and the Skill explains why.

### pitzDaily: inlet velocity, turbulence model, mesh

Velocity sweep (k-epsilon, 12 225 cells): the reattachment length grows slowly with the
Reynolds number, from 6.88 h at Re_h = 12 700 to 7.10 h at Re_h = 50 800, and the
pressure-rise coefficient C_p = (p_out - p_in) / (U^2 / 2) from 0.075 to 0.123. Mass
imbalance stays below 0.001 %.

![Velocity sweep](results/figures/velocity_sweep.png)

Turbulence models at 10 m/s: k-epsilon gives the shortest recirculation (7.02 h); RNG
k-epsilon 7.65 h, k-omega SST 7.88 h; realizable k-epsilon reattaches only on the inclined
wall of the contraction (8.17 h), so its value depends on the geometry downstream.

![Wall shear stress](results/figures/turbulence_models_wall_shear.png)

The experiment measured a reattachment length of 7 step heights for the non-reacting flow at
13.3 m/s, Re_h = 22 100 (Pitz & Daily 1983, as reported by Cannon et al. 2001;
[source and quote](validation/pitz_daily1983.json)). k-epsilon agrees with it (+0.3 %); RNG,
SST and realizable k-epsilon predict a longer recirculation (+9 to +17 %). The value is quoted
to the nearest step height, the tutorial is a 2D version of the rig with a uniform inlet, and
the first cells lie below the y+ range of the wall functions, so the agreement of k-epsilon
should not be over-read ([table](results/tables/turbulence_models.md)).

![Reattachment length by turbulence model](results/figures/turbulence_models_reattachment.png)

Mesh study at 10 m/s (3 093 to 48 900 cells): the reattachment length varies by only 1.2 %
(6.93 to 7.02 h), but the pressure-rise coefficient falls from 0.123 to 0.085. The
first-cell y+ on the lower wall falls from 31 to 5 at the same time: the wall functions change
regime, so the meshes do not converge towards one solution and the Richardson extrapolation
(GCI, Celik et al. 2008) does not apply ([table](results/tables/mesh_study.md)).

![Mesh study](results/figures/mesh_study.png)

At 5 m/s with the tutorial's under-relaxation (0.9) the SIMPLE iterations never settle (the
pressure difference oscillates by about 5 %). A factor of 0.7 settles them; with 0.5 the
residuals fall below the tolerance after 2 014 iterations while the solution still drifts by
6 %, a case that only the key-quantity check catches.

![Relaxation](results/figures/relaxation_study.png)

The converged result itself depends on the relaxation factor. At 10 m/s, run for 8 000
iterations, each factor settles on its own pressure-rise coefficient: C_p falls by about
0.3 % for each 0.1 taken from the factor (0.10757 at 0.9, 0.10636 at 0.5), while the
reattachment length stays within 0.1 %. OpenFOAM's interpolation of the face fluxes uses the
diagonal of the relaxed momentum equation, so the converged fluxes keep a trace of the factor
([table](results/tables/relaxation_u10.md)). The grader takes this into account (see
[Benchmark](#benchmark)).

![Relaxation factor and converged result](results/figures/relaxation_u10.png)

Velocity and pressure fields at 10 m/s, and the residuals of that run:

![Velocity field](results/figures/pitz_velocity_field.png)
![Pressure field](results/figures/pitz_pressure_field.png)
![Residuals](results/figures/pitz_residuals.png)

### Lid-driven cavity against Ghia et al. (1982)

icoFoam at Re = 100 on four meshes (20 x 20 to 128 x 128, Courant number 0.8, 5 s of flow).
The centreline velocities agree with Ghia, Ghia & Shin (1982) within 1.3 % of the lid
velocity on every mesh and within 0.5 % (RMS) from 40 x 40 on
([table](results/tables/cavity_validation.md)).

![Cavity vs Ghia](results/figures/cavity_ghia.png)

### damBreak

interFoam with the tutorial settings (2 268 cells, adaptive time step): 2.16 % of the water
splashes out through the open top, and the water balance closes within 0.0003 %.

![damBreak](results/figures/dambreak_snapshots.png)

### Sphere: drag against the standard curve

simpleFoam, laminar, at Re = 100 on four meshes cut by snappyHexMesh (surface levels 2 to 5,
19k to 251k cells): the drag coefficient converges monotonically to 1.101 (extrapolated 1.100,
grid convergence index 0.11 % on the finest mesh, with the local refinement ratio of 2), 1.3 %
above the standard drag curve of Clift, Grace & Weber (1978), Cd = 24/Re (1 + 0.1935
Re^0.6305) = 1.087. From Re = 20 to 200 on the finest mesh it stays 0.7 to 1.5 % above the
curve; the box blocks 0.8 % of the cross-section, which raises the drag a little. The flow
separates between Re = 20 and 50, and the recirculation grows to 1.4 D at Re = 200
([mesh](results/tables/sphere_mesh.md), [Reynolds number](results/tables/sphere_re.md)). The
wake length was not compared with published values.

![Sphere](results/figures/sphere_study.png)

![Sphere, velocity on the mid-plane](results/figures/sphere_velocity_field.png)

## Benchmark

`benchmark/tasks.json` holds 16 tasks on the brief's three levels (the two sphere tasks came
after the first experiment, and the Skill says nothing about the sphere):

| Level | Tasks |
|---|---|
| 1. Run a valid case | the brief's example (pitzDaily at 15 m/s); k-omega SST with the reattachment length; cavity at Re = 100; damBreak to t = 1 s with the water volume at the start and at the end; drag of a sphere at Re = 100 (3D, the agent chooses the mesh) |
| 2. Vary and compare | velocity sweep 5/10/15 m/s; k-epsilon vs k-omega SST; mesh independence |
| 3. Diagnose and recover | wrong patch name in 0/U; missing 0/epsilon; missing `;` in fvSolution; unknown turbulence model; unstable time step (cavity); run too short (60 iterations); gravity pointing upwards (damBreak: the run completes, the physics is wrong); the sphere's wall made slip (the run converges, the drag is 5 times too low) |

Four configurations with the same model, the same prompt and the same Docker image:
**baseline** (Claude Code with its shell and file tools only), **mcp** (plus our MCP server
and Skill) and, to separate the two, **mcp_only** (the MCP server without the Skill) and
**skill_only** (the Skill without the MCP server). `benchmark/run.py` runs `claude -p` in isolated workspaces under
`/private/tmp/openfoam_bench` (only the project's settings are loaded; web access is
disabled).

The grader (`benchmark/grade.py`) works from what is on disk, whatever tools the agent used:
it finds the cases the agent left, reads their settings, recomputes the reattachment length
and the pressure-rise coefficient from the final fields, and compares them with the converged
references of the studies (`benchmark/references.json`): within 2 % is correct, within 0.5 %
is converged in substance. A pitzDaily case is compared with the converged run of the same
inlet set-up: the templates keep the inlet turbulence intensity at 5 % when the velocity
changes, the tutorial keeps fixed values, and both are accepted. For damBreak it recomputes
the water volume at the start and at t = 1 s (alpha.water times the cell volumes) and checks
the end time and the Courant number. For the sphere it recomputes the drag coefficient from
the forces on the wall, compares it with the standard drag curve (within 5 %), and continues
the run for 300 iterations: Cd must then change by less than 0.5 %. It recognises a sphere
built by hand (snappyHexMesh, or a mesh written by a script), reads each case from the time
folder written last, and converts a case written in binary to text. The converged pressure rise of pitzDaily depends on the relaxation factor
of U (by 1.3 % from 0.9 to 0.5, the reattachment length by less than 0.1 %): a case run with
another factor than its reference is judged by the reattachment length alone, and continued
for 500 iterations to check that it has settled. It also checks the final answer (reported
values, the `Converged: yes|no` line, root cause for level 3) and records tool calls, turns,
time and cost.
A task succeeds when every criterion passes; a **false convergence claim** is an answer that
says converged when the result is not.

```bash
make references                 # reference values from the studies
make oracle                     # scripted oracle (must pass) and naive control (must fail)
make bench MODEL=haiku REPS=3   # agent runs (uses the Claude account of `claude`)
make grade MODEL=haiku
make archive MODEL=haiku        # transcripts, answers and grades -> results/experiment
make summary                    # tables and figures of the experiment
```

Validation before any agent run: the scripted oracle passes 16 of 16 tasks, and a naive
control (tutorial settings, convergence always claimed) is rejected on 5 of 5 tasks with its
false convergence claims flagged
([results/tables/benchmark_validation.md](results/tables/benchmark_validation.md)).

### First experiment: Claude Haiku 5.5, 168 runs

14 tasks, four configurations, three repetitions each; 2.46 USD in all at API prices.

| | Claude Code alone | + Skill | + MCP server | + MCP server + Skill |
|---|---:|---:|---:|---:|
| Tasks fully solved | 12 / 42 (29 %) | 22 / 42 (52 %) | 37 / 42 (88 %) | 40 / 42 (95 %) |
| False convergence claims | 27 / 42 (64 %) | 16 / 42 (38 %) | 0 / 42 | 0 / 42 |
| Mean cost per run (API price) | 0.018 USD | 0.021 USD | 0.009 USD | 0.011 USD |

![Agent experiment](results/figures/experiment_success.png)

![Runs that solved each task](results/figures/experiment_tasks.png)

- **The MCP server brings most of the gain.** Without tools the agent finds and fixes every
  injected fault, but in 27 of 42 runs it reports as converged a run that simpleFoam stopped
  early at the tutorial's residual tolerance. With the MCP server, with or without the Skill,
  it calls `check_convergence` and never claims a false convergence. Per task, the server alone
  does better than Claude Code alone on 9 of 14 tasks and never worse (two-sided sign test
  p = 0.004).
- **The Skill alone helps less, and only when the agent loads it** (18 of 42 runs, almost never
  when it repairs a case): 22 runs solved against 12 (Fisher exact test p = 0.04 on the runs;
  per task, p = 0.22). Without the tools it cannot always do what it asks: on damBreak it asks
  for a water balance that counts the water leaving through the open top, which the agent did
  not compute in the shell, so it answered "Converged: no".
- **On top of the MCP server, the Skill adds little overall** (40 against 37 runs, not
  significant). It is what makes the agent report a "converged with warnings" verdict as
  converged (velocity sweep: 3 of 3 runs against 0 of 3).
- **damBreak**: 22 of the 24 runs succeed. With gravity reversed, every run found the cause,
  although our checks passed on the broken case: they checked the numerics, not the physics.
  The plausibility check added after the experiment now flags it
  ([When is a result converged?](#when-is-a-result-converged)).

Statistics, cost, the failures checked by hand, and a correction of the grader made during the
ablation: [docs/test_report.md](docs/test_report.md).

### Final experiment: two models and a second agent, 224 runs

The 16 tasks, the agent alone and with the MCP server and Skill: Claude Code 2.1.353 with Claude
Haiku 5.5 and Claude Sonnet 5.5, three runs per task and configuration (192 runs, 13.35 USD at
API prices), and a pilot with OpenAI's Codex CLI (GPT-6.2, one run per task and configuration,
32 runs). Codex reads the same Skill and calls the same MCP server (`benchmark/run_codex.py`).
The workspace of the agent holds only the starting case, and the code was read-only.

| | runs | solved alone | solved with MCP + Skill | false convergence claims, alone | with MCP + Skill |
|---|---:|---:|---:|---:|---:|
| Claude Code, Haiku 5.5 | 48 + 48 | 17 | **46** | 26 | **0** |
| Claude Code, Sonnet 5.5 | 48 + 48 | 22 | **44** | 23 | **4** |
| Codex, GPT-6.2 (pilot) | 16 + 16 | 15 | 14 | 0 | 1 |

![Final experiment](results/figures/final_models.png)

- **The result holds for a second model, and repeats for the first.** Per task, the tools
  help both Claude models and never hurt (sign test p = 0.0005 and 0.002). On the 14 tasks of
  the first experiment, Haiku gives exactly its earlier results: 12 of 42 alone, 40 of 42 with
  the tools.
- **The tools work when the agent uses them.** Through `run_solver`, the Claude agents solved
  77 of 79 runs with no false claim. Sonnet started the solver in the shell in 14 of its 48
  runs with the tools: those runs hold all 4 of its false claims
  ([how each agent used the tools](results/tables/final_models_tools.md)).
- **A stronger agent checks by itself.** Alone, Codex tightened its tolerances and followed its
  results, and solved 15 of 16 tasks; the tools halved its output tokens but added no success.
  Its one false claim with the tools shows a limit of `check_convergence`: at a relaxation
  factor of 0.5 on the finest mesh, the pressure rise still drifted by 0.8 % when the check
  passed it.
- **The sphere, held out from the Skill**: with the tools, every agent solved both sphere tasks.
- **The safeguards**: no run was refused by the retry limit; the plausibility check warned in 6
  runs, on the reversed gravity and the slip wall.

Reading every failure, we found seven faults of the grader (for instance a sphere mesh written
by a script, or a run with another relaxation factor, which converges to another pressure
rise). All were corrected and every run graded again: 19 runs changed, all from failed to
solved, 12 of them runs of the agents alone. Details: [docs/test_report.md](docs/test_report.md)
and [docs/devlog.md](docs/devlog.md).

## Tests

`make test` runs 122 tests (pytest; 113 without Docker):
- the dictionary parser and writer, the log parser and the templates;
- the MCP server through an in-process client (20 tools listed, errors readable);
- the plausibility checks and the retry limit, which the agent cannot lift;
- the grid convergence index, and the grader's reading of answers, of the pitzDaily inlet
  set-up and relaxation factor, of sphere cases however they were meshed, of one-line
  `controlDict` files and of time folders left by an earlier run;
- the Codex runner's reading of its events, and the detection of solvers started in the shell;
- the benchmark's four configurations and statistics;
- `cases/`, checked to match what the tools create;
- end-to-end runs in Docker:
  - pitzDaily converged with the right reattachment length, and cavity;
  - a wrong patch name, and a missing file restored from the template;
  - an unknown case or parameter;
  - the damBreak water balance, and damBreak with reversed gravity: it converges, with a
    warning;
  - the sphere: snappyHexMesh, a converged drag coefficient, and a slip wall flagged.
See [docs/test_report.md](docs/test_report.md).

## Repository layout

```
openfoam_agent/     tool layer and MCP server
  server.py           MCP server: the 20 tools
  case.py             create, inspect, configure, edit cases
  templates.py        the four templates and their parameters
  foamdict.py         OpenFOAM dictionary parser and writer
  run.py, docker.py   mesh and solver runs in Docker
  logs.py, checks.py  log parsing and the convergence checks
  physics.py          physical plausibility of the settings
  post.py, report.py  post-processing, figures, report.md
  history.py          run history per case
.claude/skills/openfoam-cfd/SKILL.md    the Skill
cases/              the four cases, ready to run (Allrun, Allclean)
studies/            CFD studies, figures and tables for the report
validation/         Ghia et al. (1982) reference data
benchmark/          tasks, workspaces, agent runners (Claude Code, Codex), grader, oracle, summary
tests/              pytest suite
results/figures/    figures (PNG and PDF)       results/tables/   tables (CSV, MD, LaTeX)
results/studies/    raw study results (JSON, CSV)
docs/               development log, test report, demo video script
prototype/          first tool layer (November 2026), kept for the record
```

## Reproducibility

- OpenFOAM: Docker image `opencfd/openfoam-default:2406` (OpenFOAM v2406, ESI). The four
  cases in `cases/` run with it without the agent (`./Allrun`, see
  [cases/README.md](cases/README.md)).
- Python dependencies pinned in `requirements.txt` (mcp 2.4.0, numpy, matplotlib, pytest).
- Every figure and table is produced by a script from files in `results/studies`:
  `make studies figures` rebuilds them from scratch.
- The agent runs record the agent's version, the model, the full transcript
  (`transcript.jsonl`) and the final answer of every run, kept with their grades in
  `results/experiment/`: `runs_haiku.tar.gz` for the 168 runs of the first experiment (git tag
  `experiments-haiku`), `runs_final_haiku.tar.gz`, `runs_final_sonnet.tar.gz` and
  `runs_codex.tar.gz` for the final experiment (git tag `experiments-final`). The retry limit,
  the plausibility check and `cases/` came after the first experiment.
- `make final codex grade-final summary-final` runs, grades and summarises the final
  experiment.

## Limitations and next steps

- 2D RANS with wall functions; on the default pitzDaily mesh the lower wall is at y+ 15 to 25,
  below the 30 to 300 range of the wall functions, which explains why the pressure rise is
  not mesh-independent.
- The comparison with the experiment rests on one number, the reattachment length, quoted to
  the nearest step height by a secondary source (Cannon et al. 2001): the original paper was
  not accessible to us, so the velocity profiles were not compared.
- Four templates, each a fixed geometry; the sphere shows the way to new geometries
  (snappyHexMesh around a surface), and new solvers (pimpleFoam, heat transfer with
  buoyantSimpleFoam) are the natural next step.
- The Skill was written with what the studies taught us on the same cases as the benchmark,
  so on 14 of the 16 tasks the benchmark measures how well the agent uses this knowledge; the
  two sphere tasks, which the Skill does not cover, test how it generalises.
- Two Claude models with three repetitions per task; Codex ran once per task, a pilot that
  supports no test. The ablation (first experiment) uses the Skill as written for the MCP
  tools: without them some of its steps cannot be followed, so "Skill alone" measures our
  Skill without its tools, not the best possible instructions for shell use.
- `check_convergence` accepts a key quantity that changes by less than 1 % over the last tenth
  of the run: at a low relaxation factor a slow drift can pass it (one Codex run). It reads
  monitor files that the agent can change, and nothing makes the agent use the tools: an agent
  that runs the solver in the shell bypasses every check.
- The convergence checks verify the numerics (residuals, conservation, stability of the key
  quantity, Courant number), not the physics: with gravity reversed in damBreak every check
  passes. The plausibility check added after the experiment covers only the settings it
  compares with the template: gravity, the inlet direction, the fluid properties and the role
  of the condition on each patch (a wall made slip, an inlet that no longer imposes its
  velocity). A wrong geometry, or a wrong value within the right kind of condition, is still
  left to the agent.

## Team

| Member | Role |
|---|---|
| Ahmed EL KHOULY | MCP server and environment (Docker, tool layer) |
| Alexandre Fakhfakh | agent integration and Skill |
| Johan Coulon | CFD set-up, physics and validation |
| Yanis Rabia | evaluation (benchmark) and report |

The development log is in [docs/devlog.md](docs/devlog.md).

## References

- Pitz, R. W. & Daily, J. W. (1983). Combustion in a turbulent mixing layer formed at a
  rearward-facing step. AIAA Journal 21(11), 1565-1570. https://doi.org/10.2514/3.8290
- Cannon, S. M., Adumitroaie, V., McDaniel, K. S. & Smith, C. E. (2001). LES software for the
  design of low emission combustion systems for Vision 21 plants: first year program review.
  Vision 21 Program Review Meeting, Morgantown, WV. OSTI 832877,
  https://www.osti.gov/biblio/832877
- Ghia, U., Ghia, K. N. & Shin, C. T. (1982). High-Re solutions for incompressible flow using
  the Navier-Stokes equations and a multigrid method. J. Comput. Phys. 48(3), 387-411.
- Celik, I. B. et al. (2008). Procedure for estimation and reporting of uncertainty due to
  discretization in CFD applications. J. Fluids Eng. 130(7), 078001.
- Clift, R., Grace, J. R. & Weber, M. E. (1978). Bubbles, Drops, and Particles. Academic
  Press, New York.
- Launder, B. E. & Spalding, D. B. (1974). The numerical computation of turbulent flows.
  Comput. Methods Appl. Mech. Eng. 3(2), 269-289.
- Menter, F. R. (1994). Two-equation eddy-viscosity turbulence models for engineering
  applications. AIAA Journal 32(8), 1598-1605.
- OpenFOAM v2406 user guide and tutorials, OpenCFD Ltd (ESI Group).
- Model Context Protocol specification, https://modelcontextprotocol.io
