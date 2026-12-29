# Development log

What was done, what went wrong and how it was fixed, in order. Dates are those of the
commits and of the work sessions.

## 2026-11-04: prototype and midterm slides

- Project brief read; track B chosen: an existing agent (Claude Code) plus our own MCP server,
  Skill and benchmark.
- OpenFOAM v2406 runs in Docker (`opencfd/openfoam-default:2406`), so every team member gets
  the same version on macOS, Windows or Linux.
- First tool layer in Python (a prototype, replaced later by `openfoam_agent/`): copy the
  pitzDaily tutorial, set the inlet velocity, run blockMesh and simpleFoam, parse the residuals,
  compute the mass imbalance and the reattachment length.
- First results at 10 and 15 m/s (k-epsilon): "converged" after about 285 iterations, x_r / h
  6.93 and 7.14. The December studies showed that these runs had stopped too early (see
  below).
- Slides of the midterm defense (5 November).

## 2026-12-17: README

- README rewritten: goal, status, roles, first results.

## 2026-12-19: tool layer v1, MCP server, Skill, studies, benchmark

Tool layer (`openfoam_agent/`), written from the prototype:

- OpenFOAM dictionary parser and writer that keeps comments and formatting
  (`foamdict.py`), log parser (`logs.py`), case templates with typed parameters, units and
  ranges (`templates.py`), case inspection that finds problems before any run: syntax
  errors, missing files, boundary conditions for patches that are not in the mesh (`case.py`).
- Convergence checks (`checks.py`): residuals, mass conservation, stability of a key
  quantity, Courant number, combined into one verdict.
- Post-processing (`post.py`): wall shear stress and reattachment length, y+, velocity
  profiles, field figures, CSV and VTK export; Markdown report (`report.py`).
- MCP server with 20 tools (`server.py`), MCP Python SDK 2.4.

Skill (`openfoam-cfd`): workflow, failure playbook, three-attempt
limit, physical sanity checks, reporting rules.

CFD studies (`studies/`), validation data (`validation/ghia1982_re100.csv`), benchmark
(`benchmark/`: 12 tasks, runner, grader, oracle), 39 tests, figures and tables for the report.

### Problems found and fixed

| Problem | Cause | Fix |
|---|---|---|
| The agent only saw "Error executing tool X" when a tool failed | the MCP SDK hides the text of ordinary exceptions | every tool is wrapped; our errors are raised as `ToolError` with their message and advice |
| pitzDaily runs at 10 and 15 m/s "converged" after about 285 iterations, but the pressure difference was still oscillating (change of 5 to 7 % over the last 10 % of the run) | the tutorial's residual tolerance (1e-3) is too loose for this case | tolerance study (1e-3, 1e-4, 1e-5); 1e-4 is used for pitzDaily studies; the key-quantity check catches the problem in any case |
| Runs at 1e-5, with k-omega SST, RNG k-epsilon or the finer meshes never reached the tolerance and were judged NOT CONVERGED although their results no longer changed | residuals reach a plateau (Uy, p) above 1e-4 | third verdict, CONVERGED WITH WARNINGS: residuals dropped by at least 2 orders of magnitude, key quantity stable and mass conserved |
| At 5 m/s the pressure difference oscillated by about 5 % forever | the SIMPLE iterations do not settle with the tutorial's under-relaxation (0.9) at this Reynolds number | new template parameter `relaxation_factor`; 0.7 settles the iterations. With 0.5 the residuals fall below the tolerance while the solution still drifts: only the key-quantity check catches it |
| Setting `relaxationFactors/equations/".*"` added a second entry instead of changing the existing one | quoted regular-expression keys were not matched | key paths are split and unquoted before the lookup |
| Cavity runs failed the mass check | the check used the largest continuity error of the whole run, which comes from the impulsive start | the check uses the last part of the run |
| damBreak failed the Courant check (1.33 > 1) | with an adaptive time step the Courant number overshoots maxCo for single steps | limit of 1.5 x maxCo for adaptive time steps |
| damBreak lost 2.16 % of its water | water splashes out through the open top boundary between 0.3 and 0.6 s | a monitor integrates the water flux through the top; the balance closes with an error of 0.0002 % |
| Realizable k-epsilon had no reattachment length | it reattaches on the inclined wall of the contraction, outside the straight part of the lower wall that was searched | the search follows the whole lower wall with the wall shear stress along the wall |
| Cavity figures failed on the 128 x 128 mesh | cell centres are written with 6 significant digits, so equal coordinates differ in the last digit and the grid could not be rebuilt by sorting | cells are placed on the grid from their coordinates |
| Pure water (alpha = 1) and round-off values just below 0 were left blank in the damBreak figures | contour levels did not include the extreme values | padded contour levels |
| The GCI procedure gave an "extrapolated" pressure-rise coefficient that made no sense | the convergence ratio is above 1: the meshes do not converge monotonically, because the first-cell y+ falls from 31 to 5 and the wall functions change regime | convergence ratio checked before any extrapolation; the limitation is stated |
| The experimental reattachment length of Pitz & Daily (1983) could not be retrieved online | the publisher's page is not accessible to us | taken from a DOE report that compares LES with this experiment (Cannon et al. 2001, OSTI 832877): 7 step heights at Re_h = 22 100, stored with its source and quote in `validation/pitz_daily1983.json` |
| With gravity reversed in damBreak, every convergence check passed (water balance closed to 2e-4 %) although 43 % of the water left the domain | the checks verify the numerics (residuals, conservation, stability, Courant number), not the physics | kept as a limitation and turned into a benchmark task (L3-dambreak): the agent has to judge the physics itself |
| The grader counted as false convergence claims two runs that had converged pitzDaily at 15 m/s with the tutorial's inlet turbulence | the templates keep the inlet turbulence intensity at 5 % when the velocity changes, the tutorial keeps fixed values; the grader compared every case with the templates' set-up | the grader recognises the inlet set-up of each case and compares it with the converged run of the same set-up (two new references); all runs graded again, see the test report, section 6 |

### Pilot of the agent experiment

Four runs (tasks L1-brief and L3-patch, with and without the MCP server and Skill, Claude
Haiku 5.5): 48 to 67 s and about 0.01 USD per run (API price).

- Claude Code alone trusted simpleFoam's "SIMPLE solution converged" message in both runs and
  claimed convergence: two false convergence claims (the tutorial tolerance, see above).
- With the MCP server and Skill, L1-brief was solved as intended (tolerance 1e-4 "following
  the skill", verdict CONVERGED, x_r = 7.08 h). On L3-patch the agent found and fixed the
  wrong patch name, but ran simpleFoam through the shell (the environment note of the prompt
  showed a `docker run` example), then stopped at NOT CONVERGED, because the prompt asked to
  keep the "current settings" and also to confirm convergence, which is impossible with the
  tutorial tolerance.

Changes before the main experiment, the same for both conditions: the prompts say which
settings must be kept (the physical set-up) and that numerical settings may change, and the
level 2 prompts ask for converged results; the grader has a "result converged" criterion for
every task that asks for a converged result (all but the brief's example, which asks to
assess convergence); the `docker run` example is presented as a note for shell use; the
agent runs start with a clean environment (no variables of the Claude Code session that
launches them) and without the tools that reach outside the run (messages to other sessions,
schedules, notifications). The server instructions now also say to apply the advice of a
failed check and run again, and to prefer the tools to shell commands. The oracle still
passes 12 of 12 tasks with the stricter grader; the naive control is still rejected.

### Main agent experiment

72 runs with Claude Haiku 5.5 (12 tasks, 2 conditions, 3 repetitions), 1.04 USD in all at API
prices. With the MCP server and Skill: 34 of 36 runs solved and no false convergence claim;
without: 6 of 36 solved and 27 false convergence claims, all of them the tutorial's residual
tolerance reported as convergence. Results, statistics and the two failures with the tools
are in the test report, section 6. The summary now adds a per-task sign
test, because the runs of one task are not independent.

The measured reattachment length of Pitz & Daily (1983) was found in a DOE report that
compares LES with this experiment (see the problems table); the turbulence-model table and
figure now compare with it.

### Ablation and damBreak tasks

96 more runs with Claude Haiku 5.5, 1.42 USD at API prices. They cover two parts:
- the ablation: the MCP server without the Skill, and the Skill without the MCP server, on the
  12 tasks;
- two damBreak tasks with the four configurations: running the tutorial with its water
  volumes, and repairing a case whose gravity points upwards.

Over the 168 runs, the configurations solve:

| Configuration | Runs solved | False convergence claims |
|---|---:|---:|
| MCP server and Skill | 40 of 42 | 0 |
| MCP server alone | 37 of 42 | 0 |
| Skill alone | 22 of 42 | 16 |
| Claude Code alone | 12 of 42 | 27 |

The MCP server brings most of the gain. The Skill alone helps only when the agent loads it,
which it almost never does to repair a case. On top of the server, the Skill mainly teaches the
agent to report a "converged with warnings" verdict as converged.

While reading the failures, a bias of the grader in favour of the MCP configurations
was found and fixed (the inlet turbulence of pitzDaily, see the problems table). The damBreak
prompts state that "Converged: yes" means a valid run, because the run is transient. Details
are in the test report, section 6.

## 2026-12-20: after the experiments

The two pull requests were merged into `main`. The tag `experiments-haiku` marks the code of the
168 runs; the changes below came after them and change no experimental result.

- **Retry limit in the code.** Until then, "at most three attempts" was only an instruction in
  the Skill and in the server instructions. Now `run_solver` refuses a fourth run of a case
  without a converged result, and records the refusal in the run history. In the 83 runs that
  used the MCP server, no case had needed a fourth run.
- **Plausibility of the physics.** `inspect_case` and `check_convergence` compare gravity, the
  inlet direction and the fluid properties with the template. The reversed gravity of
  L3-dambreak now gives CONVERGED WITH WARNINGS instead of CONVERGED.
- **`cases/`.** The three cases, as `create_case` writes them, with `Allrun` and `Allclean`;
  `make cases` rewrites them and a test checks that they are up to date.

## 2026-12-20 and 21: the weak points

We listed the weak points of the project after the first experiment and worked on each.

- **A 3D case.** The `sphere` template: laminar flow past a sphere, meshed by snappyHexMesh
  around an analytic sphere, with the drag coefficient as its key quantity. The study at
  Re = 100 converges to Cd = 1.101 on four meshes, 1.3 % above the standard drag curve of
  Clift, Grace & Weber (1978); from Re = 20 to 200 it stays within 0.7 to 1.5 % of it. Two
  tasks use it (L1-sphere, L3-sphere with the wall made slip); the Skill says nothing about it.
- **Boundary conditions.** The plausibility check now compares the role of the condition on
  each patch with the template's: a wall made slip, an inlet that no longer imposes its
  velocity or a pressure no longer fixed anywhere is flagged.
- **A flaw in the first experiment.** Reading transcripts for the audit of the grader, we found
  that the agent's folder held `task.json`, with the injected fault and the expected answer, and
  that the folder's name named the task. 28 of the 84 level-3 runs read it (none with the full
  system). The runner now gives the agent a folder named by a hash, with only the starting case,
  and keeps the task in a separate record folder.
- **Audit of the grader.** 28 runs of the first experiment, two per task, were read against the
  grader: it agrees on the outcome of all 28 (`docs/grader_audit.md`). The reading was done
  with an AI assistant.
- **More models, and another agent.** The final experiment runs the 16 tasks with Claude Haiku
  5.5 and Claude Sonnet 5.5 (three runs per task and configuration) and a pilot with OpenAI's
  Codex CLI (one run per task and configuration). Claude Opus 5.5 was left out: about
  0.30 USD per run, and it used up the usage quota after two runs.
- **Problems met on the way.** Two 5-hour usage limits stopped runs, which were run again (the
  runner now stops at the first answer that reports the limit). Grading the first model while
  the second ran overloaded the machine: two Sonnet runs timed out and were run again alone, as
  was one run hit by a network error. The grader read the imposed velocity only from a
  `fixedValue` condition and rejected two spheres built with `freestreamVelocity`; it now
  reads the free-stream conditions too, and both runs pass. Codex refused every MCP tool call
  until its tools were approved in advance, since nobody can approve them in a headless run.
- **Two corrections of the grader, from the failures of the final experiment.** Four
  answers to L3-short named the cause in words the keyword list missed ("would have stopped at
  60 iterations", "only 60 iterations"); the list now has them, and the grader takes the
  expected answers from the current task list rather than from the copy made at run time. An
  answer that only gives the fix still does not count, and no answer of the first experiment
  changes. Two Sonnet runs wrote the sphere's `controlDict` on one line: the grader's
  continued run then restarted from time 0 and failed, so the runs were judged not converged
  without being checked. The grader now edits the file with the dictionary parser; both runs
  pass (Cd within 0.3 and 0.7 % of the drag curve, unchanged when continued).
- **The relaxation factor changes the converged result.** Agents that lowered the relaxation
  factor of U and ran far past convergence still ended 0.7 % from our reference pressure rise.
  Run for 8 000 iterations at 10 m/s, each factor settles on its own C_p (0.10757 at 0.9,
  0.10636 at 0.5), while x_r stays within 0.1 %: OpenFOAM's face fluxes keep a trace of the
  relaxed momentum equation (`studies`: `relaxation_u10`). The grader now judges a run with
  another factor than its reference by x_r alone, and continues it for 500 iterations: it has
  settled if C_p stays within 0.5 % at every iteration (checked on the study histories: no
  stopping point more than 0.75 % from the final value passes, nor the oscillating run at
  5 m/s). One Codex run at a factor of 0.3 had x_r within 0.04 % and C_p 2.4 % lower.
- **Three more faults of the grader.** A sphere run read from a time folder left by an earlier
  run (the agent had restarted the repaired case from 0); a sphere mesh written by a Python
  script, with no meshing dictionary, not recognised as a sphere; and fields written in binary,
  which the grader could not read. All three are corrected and tested.
- **The seven corrections together** changed 19 runs of the final experiment, all from failed
  to solved: 12 of the agents alone, 7 with the tools. No run of the first experiment changed.
  The oracle still passes 16 of 16, the naive control is still rejected on 5 of 5.
- **Final results.** Solved alone / with the MCP server and Skill, false claims alone / with:
  Haiku 17 / 46 of 48, 26 / 0; Sonnet 22 / 44 of 48, 23 / 4; Codex 15 / 14 of 16, 0 / 1. On the
  14 tasks of the first experiment, Haiku gives exactly its earlier results (12 and 40 of 42).
- **Sonnet goes round the tools.** With the MCP server, Sonnet started the solver in the shell
  in 14 of 48 runs, mostly while repairing a case; those runs hold all 4 of its false claims,
  each from a run stopped by the tutorial's tolerance. Through `run_solver` only: 34 of 34
  solved. In one run `check_convergence` said NOT CONVERGED eight times; the agent deleted the
  monitor files, which held data from earlier runs appended in the shell, until the verdict was
  CONVERGED WITH WARNINGS (the result was in fact converged). Haiku started the solver in the
  shell in 3 runs, Codex in none.
- **Codex checks by itself.** Alone, it tightened tolerances, lowered relaxation factors, ran
  thousands of iterations and solved 15 of 16 tasks; the tools halved its output tokens but
  added no success. Its one false claim with the tools is a limit of our check: on the finest
  mesh of L2-mesh at a factor of 0.5, `check_convergence` passed a pressure rise that still
  drifted by 0.8 % over 500 more iterations.
- **The safeguards in use.** No run was refused by the retry limit (in 4 runs a case used the
  three runs allowed). The plausibility warning appeared in 6 runs of Haiku and Codex, on the
  reversed gravity and the slip wall; Sonnet never called `inspect_case` on those tasks.

## 2026-12-21: related work, and success counted by completion

- **Related work checked at the source.** MetaOpenFOAM, OpenFOAMGPT (and 2.0), Foam-Agent (and
  2.0) and CFD-copilot build their own OpenFOAM agent; several OpenFOAM MCP servers are public,
  and Foam-Agent 2.0 exposes its functions to Claude Code through MCP. The midterm slides
  quoted Foam-Agent at 88 % of 110 tasks: its journal version (CMAME 2026) gives 88.2 %
  "execution success", and Foam-Agent 2.0 defines success as the cases "that ran successfully
  through the agentic framework", i.e. completion. Added to the report.
- **Success counted by completion.** `summarize.py` now also counts the runs in which every
  requested case was set up with the requested parameters and ran to a result on disk
  (`final_models_execution`). Alone, Haiku passes 48 of 48 runs that way (17 solved), Sonnet 45
  of 48 (22 solved), Codex 16 of 16 (15 solved). A benchmark that counts completion would not
  see the gap that the tools close.

## 2026-12-22: deliverables of the final defense

- **Report** on the Word template of the course (introduction, objective, organizational
  implementation, project content, technical solution, results and conclusions).
- **Demo video**: first version, which replays three recorded runs of the final experiment.
- **Slides** in the style of the midterm slides.

## 2026-12-25: final review

We went through the whole project again: the code, the documents, and what we had announced at
the midterm defense.

- **A run stopped by its time limit went on in the background.** The limit stopped the docker
  command but not the container, so the solver kept using the processor and could write in the
  case folder during the next run. The container now has a name and is killed, and the run counts
  as one of the three attempts.
- **A value without its unit.** `check_convergence` gave the mass imbalance as `0.00026`, without
  saying that it is a percentage. In their answers some agents wrote it in m³/s, or multiplied it
  by 100 (0.04 % instead of 0.0004 %). No verdict was affected, and the grader does not read this
  value. The tool now gives the unit.
- **A false alarm on damBreak.** blockMesh puts the faces that are not named in `blockMeshDict`
  (the front and the back of the tank) in a patch called `defaultFaces`. Before the mesh was made,
  `inspect_case` said that this patch did not exist, and reported three problems on a correct
  case. 10 of the 14 damBreak runs of the final experiment with our tools saw this message. All 14
  solved their task, so the agents ignored it, but a tool that gives false alarms is not trusted
  for long.
- **Small fixes.** Reading the velocity probes failed when the solver had stopped before writing
  any. The documentation of the grader said that the pressure rise changes by 1.3 % between the
  relaxation factors 0.9 and 0.5: it is 1.1 % (1.3 % is the difference with the reference run).
  The README asked for Python 3.11, but the pinned version of numpy needs 3.12.
- **A slow installation on Intel Macs.** The newest version of `cryptography`, a package needed by
  `mcp`, is no longer published in compiled form for these computers, so `make setup` compiled it
  for two minutes, and would have failed without a Rust compiler. It now takes the newest version
  that is already compiled (58 s instead of 2 min 56 s).
- **Tests**: 3 more, 126 in all. They also pass on a new clone of the repository.
- **Repository.** The Skill is now in `skills/`, and `make setup` links it where Claude Code looks
  for it. The README went from 580 to 180 lines; the details are in `docs/`. The prototype of the
  midterm was removed.

## 2026-12-29: demo video

- **Demo video**: filmed in one take with Claude Code and Haiku 5.5, on the three levels of the
  brief. The agent runs pitzDaily at 15 m/s, compares it with 10 and 20 m/s, then repairs the case
  with the wrong patch name. In the repair, the first run stopped after 283 iterations and
  `check_convergence` refused it, because the pressure was still changing by 4.8 %. The agent used
  a stricter tolerance, and the second run converged after 373 iterations. The recording is shown
  at its real speed, with short texts. It replaces the first version of 22 December.

## 2026-12-29: a case with heat transfer

At the midterm defense we had shown only pitzDaily, and we were advised to try more complex
equations. damBreak and the sphere had been added since. We added a case with heat transfer.

- **The `heatedCavity` template.** A closed box of air with a hot wall and a cold wall, solved by
  buoyantBoussinesqSimpleFoam: an equation for the temperature is added to those of the flow, and
  the temperature moves the air. The key quantity is the average Nusselt number, and
  `check_convergence` also checks that the heat that enters leaves.
- **Validation.** 7 simulations, from Ra = 1e3 to 1e6. On 160 x 160 cells, the Nusselt number is
  at most 0.7 % from the values of de Vahl Davis (1983).
- **Iterations that did not settle.** With the first relaxation factors (0.8 for the velocity), the
  coarse meshes oscillated and `check_convergence` refused them. With 0.7 they converge.
- **A patch pattern that hid a wall.** The first version named the walls with a regular expression
  in the field files, and the check of the boundary conditions did not see them. Each wall is now
  written by its name.
- **Not in the benchmark.** The case came after the experiments. We only gave one request to Haiku
  with our tools, three times: compare 0.1 K and 1 K between the walls. The three runs are solved,
  in less than a minute each. We did not run the agent alone.
- **Tests**: 8 more, 134 in all. The studies now have 43 simulations.
