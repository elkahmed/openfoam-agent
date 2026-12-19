**What the MCP server and the Skill each bring (haiku)**

| comparison (A vs B) | measure | runs A | runs B | Fisher p (runs) | tasks where A is better / worse / equal | sign test p (tasks) |
|---|---|---|---|---:|---|---:|
| MCP server and Skill vs Claude Code alone | tasks solved | 40/42 | 12/42 | 1.24e-10 | 10 / 0 / 4 | 0.00195 |
|  | false convergence claims | 0/42 | 27/42 | 2.63e-11 | 9 / 0 / 5 | 0.00391 |
| MCP server alone vs Claude Code alone | tasks solved | 37/42 | 12/42 | 3.76e-08 | 9 / 0 / 5 | 0.00391 |
|  | false convergence claims | 0/42 | 27/42 | 2.63e-11 | 9 / 0 / 5 | 0.00391 |
| Skill alone vs Claude Code alone | tasks solved | 22/42 | 12/42 | 0.0447 | 5 / 1 / 8 | 0.219 |
|  | false convergence claims | 16/42 | 27/42 | 0.0285 | 5 / 0 / 9 | 0.0625 |
| Skill added to the MCP server | tasks solved | 40/42 | 37/42 | 0.433 | 2 / 1 / 11 | 1 |
|  | false convergence claims | 0/42 | 0/42 | 1 | 0 / 0 / 14 | 1 |
| MCP server added to the Skill | tasks solved | 40/42 | 22/42 | 9.94e-06 | 8 / 2 / 4 | 0.109 |
|  | false convergence claims | 0/42 | 16/42 | 5.21e-06 | 6 / 0 / 8 | 0.0312 |

Each line compares configuration A with configuration B on the same tasks. Runs: two-sided Fisher exact test on the runs. Tasks: per task, A is better when its rate is higher for the tasks solved, or lower for the false convergence claims; two-sided sign test over the tasks, ties left out (the runs of one task are not independent).
