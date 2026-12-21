**The same benchmark with several agents and models (16 tasks)**

| agent and model | configuration | runs | solved | false convergence claims | cost per run (USD) | wall time per run (s) | Fisher p (solved) | tasks better / worse / equal | sign test p (tasks) |
|---|---|---:|---:|---:|---:|---:|---:|---|---:|
| Claude Code, Haiku 5.5 | alone | 48 | 17 | 26 | 0.0193 | 252 | - |  | - |
| Claude Code, Haiku 5.5 | with MCP server + Skill | 48 | 46 | 0 | 0.0117 | 213 | 1.70e-10 | 12 / 0 / 4 | 4.88e-04 |
| Claude Code, Sonnet 5.5 | alone | 48 | 22 | 23 | 0.136 | 378 | - |  | - |
| Claude Code, Sonnet 5.5 | with MCP server + Skill | 48 | 44 | 4 | 0.111 | 250 | 1.67e-06 | 10 / 0 / 6 | 0.00195 |
| Codex, GPT-6.2 | alone | 16 | 15 | 0 | - | 321 | - |  | - |
| Codex, GPT-6.2 | with MCP server + Skill | 16 | 14 | 1 | - | 282 | 1 | 0 / 1 / 15 | 1 |

Fisher exact test on the runs and sign test on the tasks (ties left out): the agent with the MCP server and Skill against the same agent and model alone. The per-task columns compare the tasks solved.
