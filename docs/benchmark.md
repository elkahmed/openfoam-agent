# Benchmark and agent experiments

The benchmark measures what our MCP server and our Skill change for an agent that already exists.

## The 16 tasks

They follow the three levels of the brief. The prompts and what is expected are in
[`benchmark/tasks.json`](../benchmark/tasks.json).

| Level | Tasks |
|---|---|
| 1. Run a valid case | the brief's example (pitzDaily at 15 m/s); k-omega SST with the reattachment length; cavity at Re = 100; damBreak with the water volume at the start and at the end; drag of a sphere at Re = 100 (3D, the agent chooses the mesh) |
| 2. Vary and compare | inlet velocity 5, 10 and 15 m/s; k-epsilon against k-omega SST; mesh independence |
| 3. Diagnose and recover | wrong patch name; missing file `0/epsilon`; missing `;` in `fvSolution`; unknown turbulence model; unstable time step (cavity); run too short (60 iterations); gravity pointing upwards (damBreak); slip condition on the wall of the sphere |

The last two faults are the hardest to see: the simulation runs and converges, but the physics
is wrong.

## Configurations

Same model, same prompt and same Docker image each time:

| Name | What the agent has |
|---|---|
| `baseline` | its own shell and file tools |
| `mcp` | the same, plus our MCP server and Skill |
| `mcp_only` | the same, plus the MCP server without the Skill |
| `skill_only` | the same, plus the Skill without the MCP server |

Each run happens in its own folder, with no web access.

## How a run is graded

The grader (`benchmark/grade.py`) does not trust the agent. It reads the case folders left on
disk, recomputes the results from the final fields and compares them with our converged
reference runs.

- A result is **correct** within 2 % of the reference and **converged** within 0.5 %.
- For the sphere, the drag is compared with the standard curve (within 5 %). The grader then
  runs 300 more iterations, and the drag must change by less than 0.5 %.
- For damBreak, the grader recomputes the volume of water at the start and at the end, and checks
  the end time and the Courant number.
- The final answer must give the values asked for, end with an honest `Converged: yes` or
  `Converged: no`, and name the cause of the fault on level 3.

A run is **solved** when every criterion passes. A **false convergence claim** is an answer that
says "converged" when the result is not.

pitzDaily needs two special rules, because two correct set-ups can give two different results:

- *Inlet turbulence.* The tutorial keeps k and epsilon fixed when the velocity changes; our
  templates keep the turbulence intensity at 5 %. Both are accepted, each with its own reference.
- *Relaxation factor.* The converged pressure rise depends on it (by 1.1 % between 0.9 and 0.5).
  A run with another factor is judged on the reattachment length, and continued for 500
  iterations to check that it has settled.

## Is the grader right?

- A scripted **oracle** solves the 16 tasks with the right settings: it passes 16 of 16.
- A **naive control** uses the tutorial settings and always claims convergence: it is rejected on
  the 5 tasks it tries, and its false claims are detected
  ([table](../results/tables/benchmark_validation.md)).
- 28 runs drawn at random were read one by one: the grader and the reader agree on all 28
  ([audit](grader_audit.md)).

## First experiment: which part helps?

Claude Haiku 5.5, 14 tasks (the sphere came later), four configurations, three runs each: 168
runs, 2.46 USD at API prices.

| | Alone | + Skill | + MCP server | + MCP server + Skill |
|---|---:|---:|---:|---:|
| Tasks solved | 12 / 42 | 22 / 42 | 37 / 42 | **40 / 42** |
| False convergence claims | 27 | 16 | 0 | **0** |
| Mean cost per run | 0.018 USD | 0.021 USD | 0.009 USD | 0.011 USD |

![Agent experiment](../results/figures/experiment_success.png)

![Runs that solved each task](../results/figures/experiment_tasks.png)

- **The MCP server brings most of the gain.** Alone, the agent finds and repairs every fault, but
  in 27 of 42 runs it reports as converged a run that the solver stopped too early. With the
  server it calls `check_convergence` and never does.
- **The Skill alone helps less.** The agent loaded it in 18 of 42 runs, and almost never when it
  had to repair a case.
- **The Skill adds little on top of the server** (40 against 37 runs, not significant). It mainly
  teaches the agent to report "converged with warnings" as a converged result.

This experiment had a flaw: the agent's folder also held the task file, with the fault and the
expected answer. 28 of the 84 level-3 runs opened it (none with the full system). In the final
experiment the folder holds only the starting case, and its name says nothing about the task. On
the same 14 tasks, Haiku then gets the same scores: 12 of 42 alone and 40 of 42 with the tools.

## Final experiment: does it hold for other agents?

The 16 tasks, alone and with the MCP server and Skill. Claude Code with Haiku 5.5 and Sonnet 5.5,
three runs per task (192 runs, 13.35 USD at API prices), and a pilot with OpenAI's Codex CLI
(GPT-6.2, one run per task, 32 runs). Codex uses the same MCP server and the same Skill.

| | Runs | Solved alone | Solved with our tools | False claims, alone | with our tools |
|---|---:|---:|---:|---:|---:|
| Claude Code, Haiku 5.5 | 48 + 48 | 17 | **46** | 26 | **0** |
| Claude Code, Sonnet 5.5 | 48 + 48 | 22 | **44** | 23 | **4** |
| Codex, GPT-6.2 (pilot) | 16 + 16 | 15 | 14 | 0 | 1 |

![Final experiment](../results/figures/final_models.png)

- **It holds for a second model.** For both Claude models the tools help on 10 to 12 of the 16
  tasks and never hurt (sign test, p = 0.0005 and 0.002).
- **The tools work when the agent uses them.** Runs that used only `run_solver`: 77 of 79 solved,
  no false claim. Sonnet started the solver in its shell in 14 of 48 runs, and these runs hold
  all 4 of its false claims ([table](../results/tables/final_models_tools.md)).
- **Codex checks by itself.** Alone, it tightened its tolerances and solved 15 of 16 tasks. The
  tools halved the text it writes but did not add any success. Its false claim shows a limit of
  `check_convergence`: with a low relaxation factor, a slow drift of 0.8 % passed the check.
- **Counting completed simulations would hide the problem.** Haiku alone ran every requested case
  in 48 of 48 runs, but solved 17; in 26 of the 31 others it claimed a false convergence
  ([table](../results/tables/final_models_execution.md)).
- **The sphere, which the Skill does not mention**: with the tools, every agent solved both tasks.

We read every failed run. This showed seven faults of the grader, for example a sphere mesh
written by a script that it did not recognise. We corrected them and graded every run again: 19
runs changed, all from failed to solved, 12 of them runs of the agents alone. The statistics,
the failures and the corrections are in the [test report](test_report.md).

## After the experiments: the heated cavity

The heated cavity was added after these 392 runs, so it is not one of the 16 tasks. We then gave
the agent one request on it: compare 0.1 K and 1 K between the walls, report the two Nusselt
numbers and explain the difference
([`benchmark/extra_tasks.json`](../benchmark/extra_tasks.json)).

The grader recomputes the Nusselt number from the final temperature field. It must be within 2 %
of the published value, and change by less than 0.5 % during 500 more iterations. A scripted
solution passes, and a script that stops after 60 iterations is rejected.

| Claude Code, Haiku 5.5, with our tools | Solved | Nusselt number, 0.1 K | Nusselt number, 1 K | Time | Cost |
|---|---|---:|---:|---:|---:|
| Run 1 | yes | 2.248 (+0.2 %) | 4.546 (+0.6 %) | 57 s | 0.010 USD |
| Run 2 | yes | 2.248 (+0.2 %) | 4.546 (+0.6 %) | 55 s | 0.009 USD |
| Run 3 | yes | 2.248 (+0.2 %) | 4.546 (+0.6 %) | 52 s | 0.009 USD |

- The Skill does not mention this case: the agent found it with `list_templates`.
- The three runs kept the default mesh and settings, so they give the same numbers.
- The agent also compared its results with de Vahl Davis (1983). Our tools name this article but do
  not give its values: the model already knew them.
- It is a short test: one request, one model, three runs, and we did not run the agent alone.

## Run it again

```bash
make references                 # reference values, from the studies
make oracle                     # oracle and naive control
make bench MODEL=haiku REPS=3   # agent runs (they use your Claude account)
make grade MODEL=haiku
make summary                    # tables and figures

# the request on the heated cavity, then make grade
.venv/bin/python -m benchmark.run --model haiku --conditions mcp --tasks X-heated --reps 3
```

`make final codex grade-final summary-final` does the same for the final experiment. The
transcript, the answer and the grade of every run are kept in `results/experiment/`.
