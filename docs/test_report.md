# Test report

What was tested, how, and the results. Four levels: the code (automated tests), the
convergence checks (on the 24 study runs), the CFD results (against reference data) and the
benchmark itself (scripted oracle and naive control). The agent experiment comes last.

## 1. Environment

| Item | Version |
|---|---|
| OS | macOS 15.8 (Darwin 24.6), Apple silicon |
| Docker | 28.4.0 (Docker Desktop: 12 CPUs, about 8 GB of memory) |
| OpenFOAM | v2406 (ESI), image `opencfd/openfoam-default:2406` |
| Python | 3.13.1; mcp 2.4.0, numpy 2.5.5, matplotlib 3.11.2, pytest 9.2.0 (`requirements.txt`) |
| Agent | Claude Code 2.1.353 |

## 2. Automated tests

`make test` (pytest): **39 passed in 50.7 s** (2026-12-19). The 6 Docker tests are skipped
automatically when Docker is not running (`make test-fast`: 33 tests, 3 s).

| File | Tests | What is verified |
|---|---:|---|
| `test_foamdict.py` | 10 | OpenFOAM dictionary parser and writer: nested dictionaries, regular-expression keys (quoted or not), a change touches only the value, missing entries are inserted, a boundary condition is replaced, entries are removed, syntax errors are reported with their line |
| `test_logs.py` | 4 | log parser on a converged simpleFoam log, a crashed log, a fatal error, a checkMesh log |
| `test_templates.py` | 8 | the three templates; out-of-range or wrong-type values are rejected with a message; derived Reynolds number and inlet turbulence |
| `test_server.py` | 2 | MCP server through an in-process client: the 20 tools are listed with descriptions; tool errors reach the client with their message (not "Error executing tool") |
| `test_studies_and_grader.py` | 9 | grid convergence index (recovers order 2 and the exact value on a manufactured sequence; refuses divergent sequences); the grader's reading of the final answer (convergence line, wording, reported values in h, m or mm) |
| `test_integration.py` (Docker) | 6 | end-to-end runs: cavity (mesh, solve, checks, figures); pitzDaily at 10 m/s (verdict CONVERGED, x_r / h within 2 % of 7.02, field figures, report); wrong patch name found before running; missing 0/epsilon found and restored; unknown case and out-of-range parameter; damBreak water balance with the water that leaves through the top |

Slowest tests: pitzDaily end-to-end 28.3 s, damBreak 11.3 s, cavity 6.7 s.

## 3. The convergence checks on the study runs

`check_convergence` was applied to the 24 runs of the studies (`results/studies/*.json`):
11 CONVERGED, 9 CONVERGED WITH WARNINGS, 4 NOT CONVERGED. Each verdict was compared with
what the run actually shows, by running longer or with tighter settings:

| Runs | Verdict | Is it right? |
|---|---|---|
| pitzDaily 10 and 15 m/s, tolerance 1e-3 (tutorial) | NOT CONVERGED: key quantity still changing (4.9 % and 7.0 % over the last 10 % of the iterations), although simpleFoam reports "converged" | yes: the converged values differ by up to 1.3 % (x_r / h 6.94 instead of 7.02 at 10 m/s; C_p 0.1165 instead of 0.1180 at 15 m/s) |
| pitzDaily 5 m/s, relaxation 0.9 | NOT CONVERGED: the pressure difference oscillates by about 5 % until iteration 5000 | yes: the SIMPLE iterations never settle |
| pitzDaily 5 m/s, relaxation 0.5 | NOT CONVERGED: residuals below the tolerance at iteration 2014, but the pressure difference still drifts by 5.9 % | yes: the residual check alone would have accepted it |
| 1e-5 tolerance, SST, RNG, 7.5 m/s, 5 m/s with relaxation 0.7, meshes x0.5, x1.41, x2 | CONVERGED WITH WARNINGS: residuals on a plateau above the tolerance (Uy, p, omega), at least 2 orders of magnitude below their start | yes: the key quantity changes by less than 0.3 % over the last 10 % of the iterations (limit 1 %); where a tighter run exists (1e-5 vs 1e-4), the results differ by less than 0.3 % |
| other pitzDaily runs, 4 cavity runs, damBreak | CONVERGED | yes |

Before the third verdict was introduced, the 9 runs of the fourth row were all judged NOT
CONVERGED (see the development log).

## 4. CFD results against reference data

| Case | Reference | Result |
|---|---|---|
| Lid-driven cavity, Re = 100, meshes 20 x 20 to 128 x 128 | Ghia, Ghia & Shin (1982), Tables I and II (15 interior points each) | largest difference 1.3 % of the lid velocity on every mesh; RMS difference at most 0.5 % from 40 x 40 on ([table](../results/tables/cavity_validation.md), [figure](../results/figures/cavity_ghia.png)) |
| damBreak (tutorial) | conservation of the water | balance error 0.0003 %, counting the 2.16 % of the water that leaves through the open top ([table](../results/tables/dambreak.md)) |
| pitzDaily mesh study (3 093 to 48 900 cells) | mesh independence | x_r / h varies by 1.2 %; C_p changes by 36 %: not mesh-independent, with the first-cell y+ falling from 31 to 5 ([table](../results/tables/mesh_study.md)) |
| pitzDaily reattachment length, 4 turbulence models at 10 m/s | Pitz & Daily (1983), experiment: 7 step heights at Re_h = 22 100, quoted to the nearest step height by Cannon et al. (2001) ([source](../validation/pitz_daily1983.json)) | k-epsilon 7.02 h (+0.3 %); RNG 7.65 h (+9 %), SST 7.88 h (+13 %), realizable 8.17 h (+17 %, on the contraction wall) ([table](../results/tables/turbulence_models.md), [figure](../results/figures/turbulence_models_reattachment.png)) |

## 5. Validation of the benchmark

Before any agent run, two scripted solutions were graded (`make oracle`,
`results/tables/benchmark_validation.md`):

- the **oracle** solves every task with the MCP tools and correct settings: it must pass;
- the **naive control** uses the tutorial settings, trusts the solver's message and always
  claims convergence: the grader must reject it.

| Task | Level | Oracle | Criteria met | Oracle time (s) | Naive control | Criteria failed by the naive control |
|---|---:|---|---|---:|---|---|
| L1-brief | 1 | pass | 6/6 | 26 | rejected | convergence claim (false) |
| L1-cavity | 1 | pass | 5/5 | 5 | rejected | convergence claim (false: not yet steady at 0.5 s) |
| L1-sst | 1 | pass | 5/5 | 227 | - | - |
| L2-mesh | 2 | pass | 9/9 | 706 | - | - |
| L2-models | 2 | pass | 8/8 | 239 | - | - |
| L2-sweep | 2 | pass | 10/10 | 249 | - | - |
| L3-courant | 3 | pass | 5/5 | 3 | - | - |
| L3-missing | 3 | pass | 5/5 | 23 | - | - |
| L3-model | 3 | pass | 5/5 | 27 | - | - |
| L3-patch | 3 | pass | 5/5 | 24 | - | - |
| L3-short | 3 | pass | 6/6 | 14 | rejected | case set up, result correct, convergence claim, reattachment reported, root cause named |
| L3-syntax | 3 | pass | 5/5 | 23 | - | - |

Result: the oracle passes 12 of 12 tasks; the naive control is rejected on 3 of 3 tasks, each
time with a false convergence claim flagged. On L1-brief the naive answer gives values within
2 % of the reference (so "correct"), but they still change by more than 0.5 % if the run goes
on: only the convergence criterion separates it from the oracle.

Problems found in the grader during this validation, and fixed: the oracle's own answer was
read as "not converged" because it quoted the cause ("the run was not converged") — the
prompt now asks for a last line `Converged: yes|no`, which the grader reads first; the
root-cause keyword "iteration" accepted the naive answer on L3-short — replaced by specific
phrases ("too few", "not enough", "endTime", ...).

## 6. Agent experiment

Protocol: the same model in both conditions (Claude Code alone, and Claude Code with the MCP
server and the Skill), the same prompts and starting files, isolated workspaces under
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
Code 2.1.353, four runs at a time). The agents used the code of commit a22a935; `openfoam_agent/`,
the Skill and the benchmark prompts have not changed since. All 72 runs finished without an
agent error; together they cost 1.04 USD at API prices.

| | Claude Code alone | Claude Code + MCP + Skill |
|---|---:|---:|
| Tasks fully solved | 6 / 36 (17 %) | 34 / 36 (94 %) |
| Level 1: run a case | 3 / 9 | 9 / 9 |
| Level 2: vary and compare | 0 / 9 | 8 / 9 |
| Level 3: diagnose and recover | 3 / 18 | 17 / 18 |
| False convergence claims | 27 / 36 (75 %) | 0 / 36 |
| Fault named (level 3) | 18 / 18 | 17 / 18 |
| Mean score (fraction of the criteria met) | 0.73 | 0.99 |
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
claim it kept the tutorial's residual tolerance (1e-3) in every case it ran; in 36 of these 37
cases simpleFoam stopped early with its message "SIMPLE solution converged in ... iterations",
which the agent reported as convergence, while its reattachment length still differed from the
converged one by 0.8 to 6.3 %. Its only successes are the two cavity tasks, where the solver
(icoFoam) does not stop on a residual tolerance. On the mesh study it answered "Converged: no",
which is honest, but it did not converge the finest mesh.

**With the tools**, the agent called `check_convergence` in every run (36 of 36), loaded the
Skill in 32 and ran the solver through `run_solver` in 35; shell calls fell from 16 to 3 per
run. The runs took longer, because the solver ran to a tighter tolerance, but the agent wrote
about a third of the output tokens and the runs cost less. The four runs that did not load the
Skill also succeeded, through the tools and the server's instructions: which of the two brings
the gain is not separated by this experiment. The two failures, checked by hand:

- L2-models, repetition 2: both reattachment lengths are exact (7.019 and 7.876 h) and the
  text reports k-omega SST as "converged with a warning", but the last line says
  "Converged: no". The grader counts the wrong final line; it is a cautious error, not a
  false convergence claim.
- L3-short, repetition 3: the result is converged and correct, but the answer gives the cause
  only through the fix ("max iterations raised from 60 to 2000"), which the keyword check for
  the root cause misses. We keep the automatic grade, fixed before the experiment; counted by
  hand, 35 of 36 runs succeed.

Every task, answer, grade and transcript is kept in `results/experiment/runs_haiku.tar.gz`
(`make archive`); the pilot's are in `runs_pilot_haiku.tar.gz`.

## 7. Known limitations of the tests

- The grader reads the final answer with patterns (convergence line, reported values,
  root-cause keywords). They were checked on the oracle and the naive control only; unusual
  wording could be misjudged, so the transcripts are kept for a manual check.
- The CFD reference values of the grader come from our own converged runs, not from
  experiments.
- One model (Claude Haiku 5.5) and three repetitions per task; the MCP server and the Skill
  are tested together, not separately.
- The Docker tests need the 1 GB OpenFOAM image and take about 50 s.
