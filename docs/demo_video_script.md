# Demo video script (5 minutes)

Goal: show a normal run, a parameter change and a recovery, as the brief asks, then the
benchmark result. Record the terminal (Claude Code) at a readable font size, plus the
generated figures. Each part lists what to type and what the viewer should see.

Preparation (before recording):

```bash
make setup image          # once
make test                 # all green
rm -rf runs/demo_*        # clean demo cases
claude                    # in the repository; approve the "openfoam" MCP server once
```

## 0:00 - 0:30 The problem and the system

- Show `results/figures/architecture.png`.
- Say: "From one sentence, the agent prepares, runs, checks and reports an OpenFOAM
  simulation. The MCP server gives it 20 OpenFOAM tools running in Docker; the Skill tells it
  the CFD workflow and when a result can be trusted."

## 0:30 - 1:50 Level 1: the brief's example

Prompt:

> Use the pitzDaily case. Set the inlet velocity to 15 m/s. Run a steady-state simulation.
> Output velocity and pressure fields, and assess convergence. Name the case demo_U15.

Point out while it runs:

- `create_case` with `residual_tolerance` 1e-4 (the Skill explains why: with the tutorial
  default the solver stops while the pressure difference still drifts by 7 %).
- `inspect_case`, `generate_mesh` (12 225 cells, mesh OK), `run_solver`.
- `check_convergence`: residuals, mass imbalance (about 0.0002 %), pressure difference stable.
- Open `runs/demo_U15/results/report.md` and the velocity field figure (recirculation zone,
  reattachment at about 7.1 step heights).

## 1:50 - 2:50 Level 2: parameter change

Prompt:

> Run pitzDaily at 5, 10 and 15 m/s and compare the reattachment length and the pressure
> difference in a table and a plot.

Point out: three cases, one convergence verdict each. At 5 m/s the SIMPLE iterations
oscillate with the tutorial's under-relaxation (pressure difference +/- 5 %):
`check_convergence` says NOT CONVERGED, the Skill's playbook makes the agent set
`relaxation_factor` to 0.7 and run again (CONVERGED WITH WARNINGS).

## 2:50 - 4:00 Level 3: diagnosis and bounded recovery

Before recording this part, break a case:

```bash
# creates runs/pitz_case with the inlet patch of 0/U renamed to inlet_1 (task L3-patch)
.venv/bin/python -c "from pathlib import Path; from benchmark.workspace import get_task, inject; inject(get_task('L3-patch')['setup'], Path('runs').resolve())"
```

Prompt:

> The OpenFOAM case pitz_case does not run. Find the cause, fix it with as few changes as
> possible, run it and confirm that the result is converged.

Point out: `inspect_case` reports "0/U: boundary condition for 'inlet_1', which is not a mesh
patch" before any run; the agent applies one fix, runs once, and checks convergence. The
recovery is bounded: the result of `run_solver` gives the attempt number (`attempt`,
`max_attempts`), and after three runs without a converged result the tool refuses a fourth.

## 4:00 - 4:40 Benchmark

- Show `results/figures/experiment_success.png` and the table `results/tables/experiment_by_level.md`:
  same model, same prompts, with and without the MCP server and Skill.
- Say what changed: 40 of 42 runs solved with the tools against 12 of 42 without; no false
  convergence claim with the tools against 27 of 42 without. Without the tools the agent fixes
  every fault but takes simpleFoam's "SIMPLE solution converged" message, reached with the
  tutorial's tolerance, as convergence: completion is not convergence.
- Show `results/figures/experiment_tasks.png` for the ablation: the MCP server alone solves 37
  of 42 runs with no false convergence claim, the Skill alone 22 of 42. The checks in the tools
  matter more than the instructions.

## 4:40 - 5:00 Limits and next steps

- 2D RANS with wall functions; one geometry family per template; the comparison with the
  experiment rests on one number (7 h, known to the nearest step height).
- Next: more solvers (pimpleFoam for the oscillating low-velocity case), 3D geometry with
  snappyHexMesh, a second agent (Codex) on the same MCP server.
