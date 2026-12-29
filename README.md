# OpenFOAM Agent

An LLM agent that sets up, runs and checks CFD simulations with OpenFOAM, from a request in
plain English.

SJTU-SPEIT, ICE7902P Advanced ICT Project 2, Project 8, supervised by Prof. Helin Gong.
Team: Ahmed EL KHOULY, Alexandre Fakhfakh, Johan Coulon, Yanis Rabia.

> Use the pitzDaily case. Set the inlet velocity to 15 m/s. Run a steady-state simulation.
> Output velocity and pressure fields, and assess convergence.

From this request, the agent prepares the case, generates the mesh, runs OpenFOAM in Docker,
checks that the result is converged, repairs the case when something fails, and writes a short
report with figures.

The [demo video](Demo_Video.mp4) (5 minutes) shows a normal run, a change of parameter and the
repair of a broken case.

We follow Track B of the [project brief](docs/OpenFOAM_Agent_English.pdf): we start from an
existing agent, Claude Code, and add what it lacks for CFD.

- An **MCP server** with 20 OpenFOAM tools ([`openfoam_agent/`](openfoam_agent)).
- A **Skill** with the CFD workflow and the rules to follow
  ([`skills/openfoam-cfd/SKILL.md`](skills/openfoam-cfd/SKILL.md)).
- A **benchmark** of 16 tasks with an automatic grader, to measure what the tools change
  ([`benchmark/`](benchmark)).
- **CFD studies** that compare our cases with published data ([`studies/`](studies)).

![Architecture](results/figures/architecture.png)

## Main result

A solver that stops without an error has not always converged. In our benchmark, a run counts
as solved only if the numbers are right, the result is converged and the agent reports it
truthfully. Each agent did the 16 tasks alone (with its shell), then with our tools.

| Agent | Solved alone | Solved with our tools | False convergence claims, alone | with our tools |
|---|---:|---:|---:|---:|
| Claude Code, Haiku 5.5 | 17 / 48 | **46 / 48** | 26 | **0** |
| Claude Code, Sonnet 5.5 | 22 / 48 | **44 / 48** | 23 | **4** |
| Codex, GPT-6.2 (pilot, one run per task) | 15 / 16 | 14 / 16 | 0 | 1 |

- Alone, the two Claude models run almost every simulation, but they often trust the message
  "SIMPLE solution converged" while the solution is still changing. With our tools they check
  it, and the runs also cost less.
- An earlier experiment (168 runs) tested the two parts separately: most of the gain comes from
  the MCP server.
- Codex already checks convergence by itself, so the tools add nothing to its score.

The tasks, the grader and the full results are in [docs/benchmark.md](docs/benchmark.md).

## Quick start

You need Docker, Python 3.12 or newer, and [Claude Code](https://claude.com/claude-code).

```bash
make setup        # Python environment, and the link that lets Claude Code find the Skill
make image        # downloads OpenFOAM v2406 for Docker (about 1 GB)
make test         # 134 tests (the 11 that need Docker are skipped if it is not running)
claude            # start the agent in this folder, and approve the "openfoam" MCP server
```

Then type a request, for example the one at the top of this page. Each case is a folder in
`runs/`, with its figures, its tables and a `report.md` in `results/`.

The tools also work without an agent, from Python:

```python
import openfoam_agent as oa

oa.create_case("pitz_U15", "pitzDaily", {"inlet_velocity": 15, "residual_tolerance": 1e-4})
oa.generate_mesh("pitz_U15")
oa.run_solver("pitz_U15")
print(oa.check_convergence("pitz_U15")["verdict"])     # CONVERGED: all checks passed
print(oa.compute_reattachment("pitz_U15"))             # x_r = 0.180 m = 7.08 h
```

## The tools

| Step | Tools |
|---|---|
| Look at a case | `list_templates`, `list_cases`, `inspect_case`, `read_case_file` |
| Create or change a case | `create_case`, `configure_case`, `set_boundary_condition`, `set_parameter`, `edit_case_file`, `restore_from_template` |
| Run it | `generate_mesh`, `run_solver` |
| Check it | `analyze_residual`, `check_mass_balance`, `check_key_quantities`, `check_convergence` |
| Use the results | `compute_reattachment`, `export_results`, `write_report`, `get_run_history` |

Every tool returns structured data, and an error comes back as a message that says what to do
next. The arguments are listed in [results/tables/mcp_tools.md](results/tables/mcp_tools.md).

The agent works on five cases. They can also be run without the agent, see
[cases/README.md](cases/README.md).

| Case | Solver | Flow |
|---|---|---|
| `pitzDaily` | simpleFoam | steady, turbulent, 2D: backward-facing step |
| `cavity` | icoFoam | transient, laminar, 2D: lid-driven cavity |
| `damBreak` | interFoam | transient, water and air: collapse of a water column |
| `sphere` | simpleFoam | steady, laminar, 3D: flow past a sphere, meshed with snappyHexMesh |
| `heatedCavity` | buoyantBoussinesqSimpleFoam | steady, laminar, 2D, with heat transfer: air between a hot wall and a cold wall |

## When is a result converged?

`check_convergence` looks at four things: the solver ended cleanly, the residuals are below
their tolerance (or the end time is reached with an acceptable Courant number), mass is
conserved (and heat, for the heated cavity), and the key quantity of the case no longer changes.
It gives one of three verdicts.

| Verdict | Meaning |
|---|---|
| CONVERGED | every check passes |
| CONVERGED WITH WARNINGS | the residuals stay above their tolerance but the solution no longer changes, or a physical setting looks wrong |
| NOT CONVERGED | the result must not be reported as valid |

Two rules are written in the code, so the agent cannot skip them inside the tools:

- **Physical settings.** Gravity, inlet direction, fluid properties and the type of each
  boundary condition are compared with the original case. A difference gives a warning.
- **Three attempts.** `run_solver` refuses to run a case a fourth time without a converged
  result. The agent must then stop and say what it tried.

## CFD validation

| Case | Compared with | Result |
|---|---|---|
| pitzDaily, k-epsilon | experiment of Pitz & Daily (1983): reattachment at 7 step heights | 7.02 step heights |
| cavity, Re = 100 | Ghia et al. (1982): velocity profiles | within 1.3 % of the lid velocity |
| damBreak | conservation of the water | balance closed, error of 0.0002 % |
| sphere, Re = 100 | standard drag curve (Clift et al., 1978): Cd = 1.087 | Cd = 1.101 (+1.3 %) |
| heated cavity, Ra = 1e3 to 1e6 | de Vahl Davis (1983): heat that crosses the box (Nusselt number) | largest difference 0.7 % |

The studies also show why the check above matters: with the residual tolerance of the tutorial
(1e-3), pitzDaily stops after 283 iterations while its pressure difference still changes by
4.8 %. With 1e-4 it stops after 373 iterations and the change is 0.17 %. All the studies
(tolerance, velocity, turbulence model, mesh, relaxation, heat transfer) are in
[docs/cfd_studies.md](docs/cfd_studies.md).

## Repository

```
openfoam_agent/   the MCP server (server.py) and the tools behind it
skills/           the Skill that Claude Code loads
cases/            the five OpenFOAM cases, ready to run
studies/          CFD studies, figures and tables
validation/       reference data (Ghia 1982, Pitz & Daily 1983, de Vahl Davis 1983)
benchmark/        tasks, agent runners, grader, statistics
tests/            automated tests
results/          figures, tables, study data, and the records of all the agent runs
docs/             detailed documentation
```

| Document | Content |
|---|---|
| [docs/cfd_studies.md](docs/cfd_studies.md) | the CFD studies and their validation |
| [docs/benchmark.md](docs/benchmark.md) | the tasks, the grader and the two experiments |
| [docs/test_report.md](docs/test_report.md) | what was tested, how, and the results |
| [docs/devlog.md](docs/devlog.md) | development log: problems met and how they were fixed |
| [docs/grader_audit.md](docs/grader_audit.md) | check of the grader against 28 runs read one by one |
| [docs/references.md](docs/references.md) | references |

`make studies` runs the 43 simulations of the CFD studies again (about an hour), and
`make figures` redraws the figures and tables from the data in `results/studies` (the images of
the flow fields also need the folders that `make studies` writes). Package versions are pinned
in `requirements.txt`.

## Limits

- The five geometries are fixed. A new geometry needs a new template, as we did for the sphere.
- The heated cavity was added after the experiments, so it is not one of the 16 tasks. We only
  tried one request on it, with Haiku and our tools: three runs out of three are solved
  ([details](docs/benchmark.md#after-the-experiments-the-heated-cavity)).
- The Skill was written with what we learned on the same cases as the benchmark, except the
  sphere.
- An agent that runs the solver from its shell goes around our checks. Sonnet did it in 14 of
  its 48 runs, and all 4 of its false claims come from these runs.
- The check of the physical settings does not see a wrong geometry, or a wrong value given to
  the right type of boundary condition.
- pitzDaily is a 2D simulation with wall functions, and its pressure rise still depends on the
  mesh.

## Team

| Member | Role | Main contributions |
|---|---|---|
| Ahmed EL KHOULY | MCP server and environment | OpenFOAM in Docker, the tools and the MCP server, repository, demo video |
| Alexandre Fakhfakh | Agent and Skill | Skill, agent configuration and runners, limit on retries |
| Johan Coulon | OpenFOAM and CFD | case templates, CFD studies, validation, convergence criteria |
| Yanis Rabia | Evaluation and report | benchmark, grader, statistics, figures, report |
