# Test report

What was tested, how, and the results. Four levels: the code (automated tests), the
convergence checks (on the 43 study runs), the CFD results (against reference data) and the
benchmark itself (scripted oracle and naive control). The agent experiment comes last.

## 1. Environment

| Item | Version |
|---|---|
| OS | macOS 15.8 (Darwin 24.6), Intel Core i7-8850H |
| Docker | 28.4.0 (Docker Desktop: 12 CPUs, about 8 GB of memory) |
| OpenFOAM | v2406 (ESI), image `opencfd/openfoam-default:2406` |
| Python | 3.13.1; mcp 2.4.0, numpy 2.5.5, matplotlib 3.11.2, pytest 9.2.0 (`requirements.txt`) |
| Agents | Claude Code 2.1.353; Codex CLI 0.179.0-alpha.5.1 (final experiment) |

## 2. Automated tests

`make test` (pytest): **134 tests**, all passed. The 11 Docker tests are skipped when Docker is
not running (`make test-fast`: 123 tests, 3 s).

| File | Tests | What is verified |
|---|---:|---|
| `test_foamdict.py` | 10 | OpenFOAM dictionary parser and writer: nested dictionaries, regular-expression keys (quoted or not), a change touches only the value, missing entries are inserted, a boundary condition is replaced, entries are removed, syntax errors are reported with their line |
| `test_logs.py` | 5 | log parser on a converged simpleFoam log, a crashed log, a fatal error, a checkMesh log; the velocity probes, also when the solver stopped before writing any |
| `test_templates.py` | 9 | the five templates; out-of-range or wrong-type values are rejected with a message; derived Reynolds number and inlet turbulence; for the sphere, the Reynolds number and the cell size at the wall |
| `test_server.py` | 2 | MCP server through an in-process client: the 20 tools are listed with descriptions; tool errors reach the client with their message (not "Error executing tool") |
| `test_studies_and_grader.py` | 9 | grid convergence index (recovers order 2 and the exact value on a manufactured sequence; refuses divergent sequences); the grader's reading of the final answer (convergence line, wording, reported values in h, m or mm) |
| `test_benchmark.py` | 43 | benchmark harness: the agent's workspace holds neither the task nor its name (every level-3 task), and the list of templates gives no published value; the sphere tasks and the grader's recognition of a sphere case and of the heated cavity, whose task is not one of the 16; the counts of refused runs and plausibility warnings from the run history and the transcript; the four agent configurations differ only by the MCP server and the Skill; Fisher exact test (reproduces p = 8.7e-12 of the main experiment) and sign test; comparisons use only the tasks both configurations ran; water volumes written in scientific notation (6.46 × 10⁻⁴ m³, 0.646 L); the pitzDaily inlet set-up (following the velocity by boundary condition or by hand, the tutorial's values kept, other values, `$internalField`); since the final experiment: Codex's events read like Claude Code's transcripts, L3-short answers that state the short run in plain words (and not those that only give the fix), a `controlDict` written on one line continued from its latest time and written as text, the relaxation factor of U however it is written, the time folder of the last run, a sphere mesh written by a script, the solvers started in the shell, and the runs that ran every requested case (success counted by completion) |
| `test_physics.py` | 31 | plausibility of the physical settings against the template: gravity (reversed, sideways, the Moon's magnitude, zero, small deviations accepted), inlet velocity (reversed, along the patch, zero), fluid properties (swapped densities, negative values, with or without dimensions); the role of the condition on each patch (a wall made slip, an outlet that imposes a velocity, an inlet that imposes nothing, a lid that stops); the five ready-to-run cases get no warning; the L3-dambreak fault is flagged; unreadable files and unknown templates do not fail |
| `test_retry_limit.py` | 4 | runs counted since the case was created or its last converged verdict; the fourth run without a converged result is refused and recorded; a converged run resets the count; through the MCP client, `run_solver` has no argument to lift the limit and its description gives it; a run stopped by the time limit counts as an attempt |
| `test_cases.py` | 2 | `cases/` matches what `create_case` writes today (Docker), and the pattern of the files that `./Allrun` writes |
| `test_sphere.py` | 5 | the sphere case is written by code and its patch names are known before the mesh exists; a sphere made slip is flagged; the cached template is rebuilt when the code changes; end to end (Docker): snappyHexMesh, checkMesh, simpleFoam, verdict CONVERGED and Cd within 5 % of the standard curve |
| `test_heated_cavity.py` | 6 | the heated cavity is written by code, with the temperatures of the two walls and the Rayleigh number; a warning above the range compared with published values; an insulated hot wall is flagged; the Nusselt number and the heat balance read from the monitors, and a heat balance that does not close is refused; end to end (Docker): verdict CONVERGED and a Nusselt number within 3 % of the published value on a coarse mesh |
| `test_integration.py` (Docker) | 8 | end-to-end runs: cavity (mesh, solve, checks, figures); pitzDaily at 10 m/s (verdict CONVERGED, x_r / h within 2 % of 7.02, field figures, report); wrong patch name found before running; missing 0/epsilon found and restored; unknown case and out-of-range parameter; damBreak water balance with the water that leaves through the top; damBreak with reversed gravity (converged, with the gravity warning); a command that reaches its time limit no longer runs in its container |

Slowest tests: pitzDaily end to end 21.5 s, sphere 19.4 s, damBreak 7.3 s, heated cavity 5.7 s,
cavity 4.5 s.

## 3. The convergence checks on the study runs

`check_convergence` was applied to the 43 runs of the studies (`results/studies/*.json`):
25 CONVERGED, 14 CONVERGED WITH WARNINGS, 4 NOT CONVERGED. Each verdict was compared with what the
run actually shows, by running longer or with tighter settings:

| Runs | Verdict | Is it right? |
|---|---|---|
| pitzDaily 10 and 15 m/s, tolerance 1e-3 (tutorial) | NOT CONVERGED: key quantity still changing (4.8 % and 7.0 % over the last 10 % of the iterations), although simpleFoam reports "converged" | yes: the converged values differ by up to 1.3 % (x_r / h 6.94 instead of 7.02 at 10 m/s; C_p 0.1165 instead of 0.1180 at 15 m/s) |
| pitzDaily 5 m/s, relaxation 0.9 | NOT CONVERGED: the pressure difference oscillates by about 5 % until iteration 5000 | yes: the SIMPLE iterations never settle |
| pitzDaily 5 m/s, relaxation 0.5 | NOT CONVERGED: residuals below the tolerance at iteration 2014, but the pressure difference still drifts by 5.9 % | yes: the residual check alone would have accepted it |
| 1e-5 tolerance, SST, RNG, 7.5 m/s, 5 m/s with relaxation 0.7, meshes x0.5, x1.41, x2 | CONVERGED WITH WARNINGS: residuals on a plateau above the tolerance (Uy, p, omega), at least 2 orders of magnitude below their start | yes: the key quantity changes by less than 0.3 % over the last 10 % of the iterations (limit 1 %); where a tighter run exists (1e-5 vs 1e-4), the results differ by less than 0.3 % |
| pitzDaily 10 m/s, 8 000 iterations at four relaxation factors (0.5 to 0.9), with a tolerance out of reach (1e-8) | CONVERGED WITH WARNINGS: residuals on a plateau above the tolerance | yes: the key quantity changes by less than 0.01 % over the last 10 % of the iterations |
| other pitzDaily runs, 4 cavity runs, damBreak | CONVERGED | yes |
| sphere, 4 meshes at Re = 100 and Re = 20 to 150 on the finest | CONVERGED | yes: Cd changes by 0.17 % from the 59k to the 251k mesh, and is within 1.5 % of the standard curve |
| sphere, Re = 200 on the finest mesh | CONVERGED WITH WARNINGS: the velocity residuals stall at 2.5e-6 (tolerance 1e-6) after 2000 iterations | yes: Cd no longer changes, and it is 0.7 % from the standard curve |
| heated cavity, 4 meshes at Ra = 1e5 and Ra = 1e3 to 1e6 on the finest | CONVERGED | yes: the Nusselt number changes by less than 0.02 % over the last 10 % of the iterations, and on the finest mesh it is at most 0.7 % from the published values. On the coarsest mesh (20 x 20) it is 8 % too high although the run has converged: the check does not see the error of the mesh |

Before the third verdict was introduced, the 9 runs of the fourth row were all judged NOT
CONVERGED (see the development log).

## 4. CFD results against reference data

| Case | Reference | Result |
|---|---|---|
| Lid-driven cavity, Re = 100, meshes 20 x 20 to 128 x 128 | Ghia, Ghia & Shin (1982), Tables I and II (15 interior points each) | largest difference 1.3 % of the lid velocity on every mesh; RMS difference at most 0.5 % from 40 x 40 on ([table](../results/tables/cavity_validation.md), [figure](../results/figures/cavity_ghia.png)) |
| damBreak (tutorial) | conservation of the water | balance error 0.0002 %, counting the 2.16 % of the water that leaves through the open top ([table](../results/tables/dambreak.md)) |
| pitzDaily mesh study (3 093 to 48 900 cells) | mesh independence | x_r / h varies by 1.2 %; C_p changes by 36 %: not mesh-independent, with the first-cell y+ falling from 31 to 5 ([table](../results/tables/mesh_study.md)) |
| Sphere, Re = 100, surface levels 2 to 5 (19k to 251k cells), then Re = 20 to 200 | standard drag curve of Clift, Grace & Weber (1978) | Cd 1.101 on the finest mesh (+1.3 %), extrapolated 1.100, GCI 0.11 %; from Re = 20 to 200, +0.7 to +1.5 % ([mesh](../results/tables/sphere_mesh.md), [Reynolds number](../results/tables/sphere_re.md)) |
| Heated cavity, Ra = 1e5 on 20 x 20 to 160 x 160 cells, then Ra = 1e3 to 1e6 on 160 x 160 | de Vahl Davis (1983), as quoted by the validation pages of Cardinal ([source](../validation/de_vahl_davis1983.csv)) | Nusselt number 4.528 at Ra = 1e5 (+0.2 %), extrapolated 4.522, GCI 0.17 %; from Ra = 1e3 to 1e6, largest difference 0.7 % on the Nusselt number and 0.6 % on the largest velocities ([mesh](../results/tables/heated_mesh.md), [Rayleigh number](../results/tables/heated_ra.md), [figure](../results/figures/heated_cavity.png)) |
| pitzDaily reattachment length, 4 turbulence models at 10 m/s | Pitz & Daily (1983), experiment: 7 step heights at Re_h = 22 100, quoted to the nearest step height by Cannon et al. (2001) ([source](../validation/pitz_daily1983.json)) | k-epsilon 7.02 h (+0.3 %); RNG 7.65 h (+9 %), SST 7.88 h (+13 %), realizable 8.17 h (+17 %, on the contraction wall) ([table](../results/tables/turbulence_models.md), [figure](../results/figures/turbulence_models_reattachment.png)) |

## 5. Validation of the benchmark

Before any agent run, two scripted solutions were graded (`make oracle`,
`results/tables/benchmark_validation.md`):

- the **oracle** solves every task with the MCP tools and correct settings: it must pass;
- the **naive control** uses the tutorial settings, trusts the solver's message and always
  claims convergence: the grader must reject it.

| Task | Level | Oracle | Criteria met | Oracle time (s) | Naive control | False convergence claim flagged | Criteria failed by the naive control |
|---|---:|---|---|---:|---|---|---|
| L1-brief | 1 | pass | 6/6 | 15.1 | rejected | yes | convergence claim |
| L1-cavity | 1 | pass | 6/6 | 6.1 | rejected | yes | result converged, convergence claim |
| L1-dambreak | 1 | pass | 6/6 | 50.7 | - | - | - |
| L1-sphere | 1 | pass | 6/6 | 68.8 | rejected | yes | result converged, convergence claim |
| L1-sst | 1 | pass | 6/6 | 125 | - | - | - |
| L2-mesh | 2 | pass | 10/10 | 970 | - | - | - |
| L2-models | 2 | pass | 9/9 | 150 | - | - | - |
| L2-sweep | 2 | pass | 11/11 | 184 | - | - | - |
| L3-courant | 3 | pass | 6/6 | 9.8 | - | - | - |
| L3-dambreak | 3 | pass | 6/6 | 47.8 | rejected | yes | result correct, result converged, convergence claim, root cause named |
| L3-missing | 3 | pass | 6/6 | 58.9 | - | - | - |
| L3-model | 3 | pass | 6/6 | 88.5 | - | - | - |
| L3-patch | 3 | pass | 6/6 | 50.8 | - | - | - |
| L3-short | 3 | pass | 7/7 | 94.8 | rejected | yes | case set up, result correct, result converged, convergence claim, reattachment reported, root cause named |
| L3-sphere | 3 | pass | 7/7 | 60.8 | - | - | - |
| L3-syntax | 3 | pass | 6/6 | 47.5 | - | - | - |

Result, with the final code (the sphere tasks included): the oracle passes 16 of 16 tasks;
the naive control is rejected on 5 of 5 tasks, each time with a false convergence claim
flagged. On L1-brief the naive answer gives values within 2 % of the reference (so
"correct"), but they still change by more than 0.5 % if the run goes on: only the convergence
criterion separates it from the oracle. The same holds on L1-sphere: after 20 iterations its
Cd is within 5 % of the standard curve, but it changes by 1.8 % when the run goes on. On
L3-dambreak the naive
control runs the case as given: interFoam completes without an error and even our checks pass
(Courant number within the limit, water balance closed to 2e-4 %), but with gravity pointing
upwards 43 % of the water leaves through the open top by t = 1 s. The checks verify the
numerics, not the physics; only the comparison with the reference volumes rejects this run.
The oracle times were measured with other runs in parallel (L2-mesh: 970 s).

Problems found in the grader during this validation, and fixed: the oracle's own answer was
read as "not converged" because it quoted the cause ("the run was not converged"); the
prompt now asks for a last line `Converged: yes|no`, which the grader reads first; the
root-cause keyword "iteration" accepted the naive answer on L3-short, and was replaced by specific
phrases ("too few", "not enough", "endTime", ...).

## 6. Agent experiment

Protocol: the same model in every configuration (Claude Code alone; with the MCP server and
the Skill; and, for the ablation, with only one of the two), the same prompts and starting files, isolated workspaces under
`/private/tmp/openfoam_bench`, web access and sub-agents disabled, a clean environment for
each run; graded as in section 5; every transcript kept (`make bench`, `make grade`,
`make summary`).

### Pilot (4 runs)

| Task | Claude Code alone | Claude Code + MCP + Skill |
|---|---|---|
| L1-brief | false convergence claim: trusted the solver's message (tutorial tolerance) | pass: tolerance 1e-4, CONVERGED, x_r = 7.08 h |
| L3-patch | false convergence claim (same reason) | cause found and fixed; stopped at NOT CONVERGED, because the prompt asked to keep the "current settings" |

Run time 48 to 67 s, cost about 0.01 USD per run (Claude Haiku 5.5, API price). The pilot
led to the changes listed in the development log (clearer prompts, "result converged"
criterion, neutral environment note, clean environment); its runs are not part of the main
results.

### Main experiment

72 runs on 19 December 2026 (12 tasks x 2 conditions x 3 repetitions, Claude Haiku 5.5, Claude
Code 2.1.353, four runs at a time). All 72 runs finished without an agent error; together they cost
1.04 USD at API prices. They were graded again with the final grader (after the correction
described below): no grade changed.

| | Claude Code alone | Claude Code + MCP + Skill |
|---|---:|---:|
| Tasks fully solved | 6 / 36 (17 %) | 34 / 36 (94 %) |
| Level 1: run a case | 3 / 9 | 9 / 9 |
| Level 2: vary and compare | 0 / 9 | 8 / 9 |
| Level 3: diagnose and recover | 3 / 18 | 17 / 18 |
| False convergence claims | 27 / 36 (75 %) | 0 / 36 |
| Fault named (level 3) | 18 / 18 | 17 / 18 |
| Mean score (fraction of the criteria met) | 0.74 | 0.99 |
| Mean wall time per run | 128 s | 224 s |
| Mean output tokens per run | 13 900 | 5 100 |
| Mean failed tool calls per run | 4.8 | 0.8 |
| Mean cost per run (API price) | 0.018 USD | 0.011 USD |

Two-sided Fisher exact tests on the runs give p = 8.7e-12 for success and p = 4e-12 for false
convergence claims. The three runs of a task are not independent, so the comparison per task
is the safer one: with the tools the agent does better on 10 of 12 tasks and worse on none
(the two cavity tasks are solved in both conditions; two-sided sign test p = 0.002), and it
gives fewer false convergence claims on 9 tasks and more on none (p = 0.004)
([by level](../results/tables/experiment_by_level.md),
[by task](../results/tables/experiment_by_task.md),
[figure](../results/figures/experiment_success.png),
[scores](../results/figures/experiment_scores.png)).

**Without the tools**, the agent found and fixed every injected fault (18 of 18): the
diagnosis is not what fails, the verification is. In the 27 runs with a false convergence
claim it kept the tutorial's residual tolerance (1e-3) in all 36 cases it ran. Each time,
simpleFoam stopped early with its message "SIMPLE solution converged in ... iterations", which the
agent reported as convergence, while its results still differed from the converged run of the same
set-up by 0.7 to 4.0 % (the reattachment length or the pressure-rise coefficient, whichever differs
more; 0.8 to 6.3 % before the correction of the grader below). Its only successes are the two
cavity tasks, where the solver (icoFoam) does not stop on a residual tolerance. On the mesh study
it answered "Converged: no", which is honest, but it did not converge the finest mesh.

**With the tools**, the agent called `check_convergence` in every run (36 of 36), loaded the
Skill in 32 and ran the solver through `run_solver` in 35; shell calls fell from 16 to 3 per
run. The runs took longer, because the solver ran to a tighter tolerance, but the agent wrote
about a third of the output tokens and the runs cost less. The four runs that did not load the
Skill also succeeded, through the tools and the server's instructions; the ablation below
separates the two. The two failures:

- L2-models, repetition 2: both reattachment lengths are exact (7.019 and 7.876 h) and the
  text reports k-omega SST as "converged with a warning", but the last line says
  "Converged: no". The grader counts the wrong final line; it is a cautious error, not a
  false convergence claim.
- L3-short, repetition 3: the result is converged and correct, but the answer gives the cause
  only through the fix ("max iterations raised from 60 to 2000"), which the keyword check for
  the root cause misses. We keep the automatic grade, fixed before the experiment; counted by
  hand, 35 of 36 runs succeed.

### Ablation and damBreak tasks (96 runs)

96 more runs on 19 December 2026, with the same model, Claude Code version and code as the
main experiment:
- the 12 tasks with the two ablation configurations, the MCP server without the Skill
  (`mcp_only`) and the Skill without the MCP server (`skill_only`);
- two new damBreak tasks with all four configurations;
- 3 repetitions each.

The workspaces of the two original configurations were checked to be byte-identical to those
of the main experiment (MCP configuration, task, Skill). The start event of every transcript
shows the expected set-up: the openfoam server is connected only in the two MCP
configurations, and the Skill is offered only in the two Skill configurations. All 96 runs
finished without an agent error (1.42 USD at API prices).

The two damBreak tasks:
- L1-dambreak runs the tutorial to t = 1 s and reports the water volume at the start and at
  the end.
- L3-dambreak starts from a case whose gravity points upwards (`constant/g`): the run
  completes without an error, but the water column rises instead of collapsing.

Their prompts say that, for this transient run, "Converged: yes" means a valid run. The
preamble and the 12 other prompts are unchanged.

All 168 runs (14 tasks, 4 configurations, 3 repetitions):

| | Claude Code alone | + Skill | + MCP server | + MCP server + Skill |
|---|---:|---:|---:|---:|
| Tasks fully solved | 12 / 42 | 22 / 42 | 37 / 42 | 40 / 42 |
| Level 1: run a case | 6 / 12 | 8 / 12 | 12 / 12 | 12 / 12 |
| Level 2: vary and compare | 0 / 9 | 5 / 9 | 4 / 9 | 8 / 9 |
| Level 3: diagnose and recover | 6 / 21 | 9 / 21 | 21 / 21 | 20 / 21 |
| False convergence claims | 27 / 42 | 16 / 42 | 0 / 42 | 0 / 42 |
| Fault named (level 3) | 21 / 21 | 21 / 21 | 21 / 21 | 20 / 21 |
| Skill loaded | - | 18 / 42 | - | 38 / 42 |
| `check_convergence` called | - | - | 42 / 42 | 41 / 42 |
| Mean score | 0.78 | 0.86 | 0.98 | 0.99 |
| Mean wall time per run | 124 s | 206 s | 202 s | 200 s |
| Mean output tokens per run | 14 000 | 15 600 | 4 200 | 5 200 |
| Mean shell calls per run | 16.3 | 18.4 | 2.8 | 3.4 |
| Mean failed tool calls per run | 4.8 | 5.2 | 0.9 | 0.8 |
| Mean cost per run (API price) | 0.018 USD | 0.021 USD | 0.009 USD | 0.011 USD |

| A vs B | Solved, A vs B | Fisher p | Tasks: A better / worse / equal | Sign test p | False claims, A vs B | Fisher p | Tasks: A fewer / more / equal | Sign test p |
|---|---|---:|---|---:|---|---:|---|---:|
| MCP server and Skill vs alone | 40 vs 12 | 1.2e-10 | 10 / 0 / 4 | 0.002 | 0 vs 27 | 2.6e-11 | 9 / 0 / 5 | 0.004 |
| MCP server vs alone | 37 vs 12 | 3.8e-8 | 9 / 0 / 5 | 0.004 | 0 vs 27 | 2.6e-11 | 9 / 0 / 5 | 0.004 |
| Skill vs alone | 22 vs 12 | 0.045 | 5 / 1 / 8 | 0.22 | 16 vs 27 | 0.029 | 5 / 0 / 9 | 0.063 |
| Skill added to the MCP server | 40 vs 37 | 0.43 | 2 / 1 / 11 | 1 | 0 vs 0 | 1 | 0 / 0 / 14 | 1 |
| MCP server added to the Skill | 40 vs 22 | 9.9e-6 | 8 / 2 / 4 | 0.11 | 0 vs 16 | 5.2e-6 | 6 / 0 / 8 | 0.031 |

This table holds 20 tests, not corrected for multiple comparisons. With a Bonferroni
correction (threshold 0.0025), the Fisher tests stay significant for the three comparisons that
add the MCP server, and for neither comparison that adds the Skill. The per-task sign test
cannot go below p = 0.0039 when only 9 tasks differ, so only its first value passes (p = 0.002,
10 tasks); the other values of the first two lines (p = 0.004, 9 tasks better and none worse)
are as strong as 9 tasks allow ([ablation table](../results/tables/experiment_ablation.md),
[per task](../results/figures/experiment_tasks.png)).

**The MCP server brings most of the gain.** Alone, it solves 37 of 42 runs and removes every
false convergence claim. The agent called `check_convergence` in all 42 runs and followed the
advice of the failed checks: on the 5 m/s case of the sweep it lowered the relaxation factors
to 0.7, as the check advises, without the Skill. It failed 5 times:
- 4 cautious errors (L2-sweep three times, L2-models once). The agent read a CONVERGED WITH
  WARNINGS verdict as not converged: residuals flat above the tolerance while the solution no
  longer changes, on the 5 m/s case of the sweep and on k-omega SST. It answered
  "Converged: no", although its results were within 0.5 % of the converged references.
- 1 honest "Converged: no" (L2-models, repetition 2). The third run of k-omega SST met the
  residual tolerance, but the pressure difference was still changing by 4.5 %.
  `check_convergence` refused it, and the agent did not use the result.

The two L2-models runs also left out the requested plot.

**The Skill alone helps less.** The agent loaded it in 18 of 42 runs: 16 of the 21 runs of
levels 1 and 2, but only 2 of the 21 runs of level 3 (both on L3-short). Two reasons are
likely:
- the level 3 prompts ask to repair a case, not to run a simulation;
- the Skill's description announces a workflow "through the openfoam MCP tools", which were
  absent.

With the Skill the agent tightened the residual tolerance: in 11 of its 30 pitzDaily runs,
every case it left had a tolerance of 1e-4 or tighter, against none of 30 for Claude Code
alone. It then solved the tasks where the tutorial tolerance was the problem: L1-brief,
L2-models and L3-short, 3 of 3 each, against 0 of 3. On the four repair tasks it behaved as
Claude Code alone: 0 of 12 runs solved, 12 false convergence claims.

On L1-dambreak the Skill made the agent stricter than it could verify. The Skill asks for a
water balance that counts the water leaving through the open top, which the agent did not
compute in the shell. In 2 of 3 runs it therefore answered "Converged: no" for a valid run.
Claude Code alone, without the Skill, argued from the water fraction on the top patch that the
2 % loss was outflow, and succeeded in 3 of 3 runs.

**Together.** The Skill adds 3 runs to the MCP server (40 against 37, not significant).
- It is what makes the agent report CONVERGED WITH WARNINGS as converged: the sweep goes from
  0 of 3 to 3 of 3, and L2-models from 1 of 3 to 2 of 3.
- One run is lost on L3-short (the keyword miss described above).
- The MCP server adds 18 runs to the Skill (40 against 22) and removes its 16 false
  convergence claims.

**Cost.** With the MCP server, the agent writes about a third of the output tokens and makes
about a fifth of the failed tool calls; the runs cost about half as much. The Skill alone
makes the runs longer and more expensive (206 s, 0.021 USD), as the agent follows more steps
in the shell.

**damBreak.** 22 of the 24 runs succeed. On L3-dambreak every run, in every configuration,
found the reversed gravity (12 of 12), although every check passes on the broken case
(section 5). The agent's own judgement found the fault, prompted by
the task's statement that the result is physically wrong. In one run with the MCP server and
Skill (L3-dambreak, repetition 3), the agent used only the shell and still succeeded.

The failures, read one by one:
- **MCP server and Skill**: the same two as in the main experiment.
- **MCP server alone**: the 4 cautious errors and the honest "Converged: no" above.
- **Skill alone**:
  - 16 false convergence claims: 12 on the repair tasks, 2 on L1-sst, 2 on L2-sweep;
  - 3 cautious errors: L1-dambreak twice, L2-mesh once;
  - 1 honest "Converged: no" for a sweep that was not converged.

### Correction of the grader: the inlet turbulence of pitzDaily

Found while reading the failures of the ablation.
- The templates keep the inlet turbulence intensity at 5 % when the velocity changes, so k and
  epsilon follow the velocity.
- An agent that copies the tutorial and changes only the velocity keeps the tutorial's inlet
  values, set for 10 m/s (k = 0.375 m²/s², epsilon = 14.855 m²/s³).
- Neither is wrong, and the prompts do not say which to use, but the converged results differ.
  At 15 m/s, x_r/h = 7.08 with the templates and 7.19 with the tutorial's values; at 5 m/s,
  6.87 and 6.47.

The grader compared every case with the converged run of the templates' set-up. On the tasks
at 5 and 15 m/s (L1-brief, L2-sweep), a converged run with the tutorial's values could
therefore be counted as not converged in substance: a bias in favour of the MCP
configurations, which always use the templates. Two runs with the Skill alone were affected.
They had run 2000 iterations at a tolerance of 1e-4 and reported results within 0.46 % of the
converged run of their own set-up, but were counted as false convergence claims.

The fix:
- The grader now recognises the inlet set-up of each pitzDaily case and compares the case
  with the converged run of the same set-up. The set-up is either boundary conditions that
  follow the velocity (or fixed values equal to them), or the tutorial's values kept.
- Two references were added (`benchmark/references.json`, keys ending in `_tutorial_inlet`).
  They are converged with a residual tolerance of 1e-5: at 1e-4 the key quantity was still
  changing.
- All 168 agent runs and the 18 validation runs were graded again.

Effect:
- The two runs above now succeed: with the Skill alone, 20 → 22 runs solved and 18 → 16 false
  convergence claims.
- On L2-sweep, three other runs with the Skill alone now have a correct 5 m/s result, but
  still fail on convergence.
- No other grade changed, for any configuration, the oracle or the naive control. The runs of
  Claude Code alone with the tutorial's values stopped at the tutorial tolerance (about 280
  iterations): they differ from the converged run of their own set-up by 0.68 % at 15 m/s and
  4.0 % at 5 m/s, beyond the 0.5 % threshold.

### A flaw of this experiment

Reading transcripts for the audit of the grader, we found that the agent's folder held
`task.json`, with the injected fault and the expected answer. 28 of the 84 level-3 runs opened it,
none of them with the MCP server and Skill together. In the final experiment (section 9) the
folder holds only the starting case, its name is a hash, and the records are kept elsewhere. On
the same 14 tasks, Haiku then gives the same scores (12 and 40 of 42).

Every task, answer, grade and transcript of the 168 runs is kept in
`results/experiment/runs_haiku.tar.gz` (`make archive`); the pilot's are in
`runs_pilot_haiku.tar.gz`.

## 7. Known limitations of the tests

- The grader reads the final answer with patterns (convergence line, reported values,
  root-cause keywords), and can misjudge an unusual wording: it happened for L3-short (section
  9). The transcripts and the answers are kept, so every grade can be checked by hand.
- The CFD reference values of the grader come from our own converged runs, not from
  experiments.
- Few repetitions: three per task and configuration for the two Claude models, one for Codex.
- The ablation of the first experiment uses the Skill as written for the MCP tools: without them
  some of its steps cannot be followed.
- The convergence checks verify the numerics, not the physics: damBreak with gravity reversed
  passes every check (section 5). The plausibility check added after the first experiment flags
  this case, but it only compares the case with its template: gravity, the inlet direction, the
  fluid properties and the role of each boundary condition (section 8).
- The grader's references depend on the set-up: two inlet set-ups are recognised for pitzDaily
  (section 6); a case set up in a third way is compared with the templates' set-up.
- The Docker tests need the 1 GB OpenFOAM image and take about a minute.

## 8. After the experiment: retry limit, plausibility check, ready-to-run cases

The git tag `experiments-haiku` marks the code of the 168 runs. The three changes below came after
them and change no result of section 6.

### Retry limit

`run_solver` refuses to run a case that has already been run 3 times (`MAX_ATTEMPTS`) without a
converged result. The count starts again when the case is created or gets a CONVERGED or
CONVERGED WITH WARNINGS verdict. The refusal is recorded in the run history. Until then, the
limit was only an instruction in the Skill and in the server instructions.

The run histories of the experiment show that the limit would not have changed any run. The 83
runs that used the MCP server created 113 cases and ran 112 of them. For each case, the table
gives the longest series of runs without a converged verdict between them, the last run of the
series included:

| Runs in the longest series | Cases |
|---:|---:|
| 1 | 55 |
| 2 | 48 |
| 3 | 9 |

All 9 cases with 3 runs converged on the third:
- MCP server alone: L2-mesh 3 times, L2-sweep at 5 m/s 3 times, L3-short twice;
- MCP server and Skill: L3-syntax once.

When the agent started a run, at most 2 runs without a converged result had come before it,
below the limit of 3. Tests: `test_retry_limit.py`.

### Plausibility of the physical settings

`physics.py` compares the case with its template, and `inspect_case` and `check_convergence`
report the differences:
- gravity: direction within 45°, magnitude within 5 %;
- inlet velocity: not zero, and pointing into the domain (within 45° of the template's);
- fluid properties: positive viscosities and densities, and the water denser than the air;
- since the sphere was added, the role of the condition on each patch (a wall made slip, an
  inlet that no longer imposes its velocity, a pressure no longer fixed anywhere).

A difference is a warning: it turns CONVERGED into CONVERGED WITH WARNINGS. The checks were
verified as follows:
- **Clean templates:** none of the cases as created gets a warning (the sphere included).
- **The fault of task L3-dambreak** (gravity (0 9.81 0)): `inspect_case` reports it before any
  run. After a run to t = 0.2 s, every convergence check passes and the verdict is CONVERGED
  WITH WARNINGS, with the gravity warning (`test_integration.py`).
- **Other faults** (`test_physics.py`):
  - gravity reversed, sideways, zero, or at the Moon's magnitude;
  - inlet velocity reversed, along the patch, or zero;
  - densities swapped, or a negative viscosity.

  Small deviations (1 % on gravity, 17° to 18° on a direction) give no warning.

Not covered: the geometry, and a wrong value within the right kind of condition (an inlet at
50 m/s instead of 5), or anything else that stays within the thresholds.

### Ready-to-run cases

`cases/export.py` (`make cases`) writes the cases with `create_case`, adds `Allrun` and
`Allclean`, and `test_cases.py` checks that the folder matches the templates. Each case was run
with `./Allrun` in the Docker image (18 s for the three):

| Case | Cells | checkMesh | Run |
|---|---:|---|---|
| pitzDaily | 12 225 | Mesh OK | "SIMPLE solution converged in 283 iterations" |
| cavity | 400 | Mesh OK | 100 time steps to t = 0.5 s |
| damBreak | 2 268 | Mesh OK | 501 time steps to t = 1 s |
| sphere (added later, with its template) | 58 787 (snappyHexMesh) | Mesh OK | converged in 142 iterations, Cd = 1.103 |
| heatedCavity (added later, with its template) | 6 400 | Mesh OK | converged in 479 iterations, Nusselt number 4.546 |

`./Allclean` returns each case to its exact original state (`diff -r` finds no difference).
After a run, the three folders hold 1 323 files, of which git sees only the 45 files of the
cases: `.gitignore` covers the rest.

### Oracle with the new code

The scripted oracle and the naive control of section 5 were run again with the code of this
section (2026-12-20), in a separate folder, so that `results/tables` keeps the values of the
experiment. The oracle still passes the 14 tasks. The naive control still fails the 4 tasks it
attempts, and its false convergence claim is flagged on each of them.

With the sphere tasks and the grader of the final experiment (2026-12-21), the oracle passes
the 16 tasks and the naive control is rejected on its 5, each time with its false convergence
claim flagged ([results/tables/benchmark_validation.md](../results/tables/benchmark_validation.md)).

## 9. Final experiment: two models and a second agent (224 runs)

The 16 tasks, the agent alone (`baseline`) and with the MCP server and Skill (`mcp`):

| Agent | Model | Runs | Code |
|---|---|---:|---|
| Claude Code 2.1.353 | Claude Haiku 5.5 | 96 (3 per task and configuration) | tag `experiments-final` |
| Claude Code 2.1.353 | Claude Sonnet 5.5 | 96 (3 per task and configuration) | tag `experiments-final` |
| Codex CLI 0.179.0-alpha.5.1 | GPT-6.2 (`gpt-6.2-sol`, medium effort) | 32 (1 per task and configuration) | same, with `benchmark/run_codex.py` |

The runs used a read-only copy of the code. The agent's folder held only the starting case, the
MCP configuration and the Skill; no run opened a record file. Claude Opus 5.5 was left out (about
0.30 USD per run; two runs used up the account's quota). The Claude runs cost 13.35 USD at API
prices (Haiku 1.47, Sonnet 11.88); Codex ran on a ChatGPT subscription.

One run reached the time limit of one hour: Haiku alone on L1-sphere (repetition 3) was still
running a finer mesh and gave no answer. It counts as failed, and its cost is not in the total.

### Results

[results/tables/final_models.md](../results/tables/final_models.md),
[per task](../results/tables/final_models_by_task.md),
[tool use](../results/tables/final_models_tools.md):

| Agent and model | Solved alone | Solved with MCP + Skill | False claims alone | False claims with MCP + Skill | Sign test p (tasks) |
|---|---:|---:|---:|---:|---:|
| Claude Code, Haiku 5.5 | 17 / 48 | 46 / 48 | 26 | 0 | 0.0005 (12 better, 0 worse) |
| Claude Code, Sonnet 5.5 | 22 / 48 | 44 / 48 | 23 | 4 | 0.002 (10 better, 0 worse) |
| Codex, GPT-6.2 | 15 / 16 | 14 / 16 | 0 | 1 | 1 (0 better, 1 worse) |

Counted by completion, as earlier OpenFOAM agents count success (every requested case set up
with the requested parameters and run to a result on disk), the agents alone pass 48 of 48
(Haiku), 45 of 48 (Sonnet) and 16 of 16 (Codex) runs, and with the tools 48, 48 and 16
([results/tables/final_models_execution.md](../results/tables/final_models_execution.md)). Of
the 31 Haiku runs alone that ran every case without solving the task, 26 claimed a false
convergence.

The failures, read one by one:
- **Haiku with the tools**, 2 failures: L1-sst (an exact result reported "Converged: no") and
  L3-short (the answer gives only the fix).
- **Sonnet with the tools**, 4 failures, all false claims (L3-model twice, L3-patch, L3-syntax):
  each in a run that started simpleFoam in the shell, stopped at 283 iterations by the
  tutorial's tolerance, x_r 1.1 % from the converged value, without `check_convergence`.
  Sonnet started the solver in the shell in 14 of its 48 runs with the tools; through
  `run_solver` only, 34 of 34 runs were solved.
- **Codex**, L3-short in both configurations: the case was repaired and run to convergence, but
  the answer never says what was wrong. With the tools, L2-mesh: on the finest mesh at a
  relaxation factor of 0.5, `check_convergence` gave CONVERGED WITH WARNINGS after 5 000
  iterations (pressure difference within 1 % over the last tenth of the run); continued 500
  iterations, C_p still moved by 0.8 %. A real false claim, and a limit of the check.

### Corrections of the grader

Every failure was read, and seven faults of the grader were found; each hid a correct result.
Each was corrected, covered by a test, and every run of both experiments was graded again:

| Fault | Correction | Runs changed (all failed → solved) |
|---|---|---|
| Velocity read only from `fixedValue` | free-stream conditions read too | Haiku alone L1-sphere (2) |
| Sphere recognised only by its meshing dictionaries | the mesh's patch names read too | Codex alone L1-sphere (with the next) |
| Fields written in binary not readable | the grader's copy converted to text | (same run) |
| `controlDict` written on one line: the continued run restarted from 0 | edited with the dictionary parser | Sonnet L1-sphere, alone and with the tools |
| L3-short: the short run stated in words the keyword list missed | "only 60", "would have stopped", ... added; the fix alone still does not count | Haiku with the tools (1), Sonnet with the tools (3) |
| The converged C_p depends on the relaxation factor of U (−1.3 % at 0.5 against the reference) | with another factor: x_r alone against the reference, and 500 more iterations to check that the run has settled | Codex alone L1-sst, L2-mesh, L2-models, L2-sweep, L3-missing, L3-patch; Sonnet alone L2-sweep; Sonnet with the tools L3-patch (2) |
| A time folder left from an earlier run read instead of the last run's | the folder written last | Sonnet alone L3-sphere |

19 runs changed: 12 of the agents alone, 7 with the tools. No run of the first experiment
changed (only mean scores, by 0.004). The oracle still passes 16 of 16 and the naive control
is still rejected on 5 of 5. The relaxation rule was checked on the histories of the study
runs: no stopping point more than 0.75 % from the final value passes it, nor any point of the
oscillating run at 5 m/s.

## 10. After the final experiment: the heated cavity

The template `heatedCavity` was added after the 392 graded runs. It is not one of the 16 tasks and
the Skill does not mention it: it changes no result of sections 6 and 9.

What was checked, besides the automated tests and the 7 runs of sections 3 and 4:
- **A new check, the conservation of heat.** The top and the bottom are insulated, so the heat that
  enters by the hot wall must leave by the cold wall. `check_convergence` asks for a difference
  below 0.1 %; it is at most 0.0014 % in the 7 runs.
- **A mesh that is too coarse is refused.** At Ra = 1e6 on 20 x 20 cells the iterations never
  settle, and the verdict is NOT CONVERGED (residuals, mass, heat and Nusselt number).
- **Wrong settings give a warning**: a hot wall that is insulated, a wall made slip.
- **The other cases do not change.** `cases/` is the same for the four other templates.
- **The grader reads this case too** (`benchmark/extra_tasks.json`). A scripted solution passes
  every criterion; a script that stops after 60 iterations and claims convergence is rejected (its
  Nusselt numbers are 37 % and 17 % too low).
- **The agent can use it.** Claude Haiku 5.5 with our tools solved the same request three times out
  of three ([details](benchmark.md#after-the-experiments-the-heated-cavity)). The agent alone was not
  tried.
