**Runs that ran every requested case, against runs that solved the task**

| agent and model | configuration | runs | every requested case ran | solved | ran but not solved | these runs: false convergence claims |
|---|---|---:|---:|---:|---:|---:|
| Claude Code, Haiku 5.5 | alone | 48 | 48 | 17 | 31 | 26 |
| Claude Code, Haiku 5.5 | with MCP server + Skill | 48 | 48 | 46 | 2 | 0 |
| Claude Code, Sonnet 5.5 | alone | 48 | 45 | 22 | 23 | 20 |
| Claude Code, Sonnet 5.5 | with MCP server + Skill | 48 | 48 | 44 | 4 | 4 |
| Codex, GPT-6.2 | alone | 16 | 16 | 15 | 1 | 0 |
| Codex, GPT-6.2 | with MCP server + Skill | 16 | 16 | 14 | 2 | 1 |

Every requested case ran: each case the task asks for was set up with the requested parameters and has a result on disk, right or wrong, converged or not. Solved: every criterion of the task met (result within 2 % of the converged reference, converged, convergence stated truthfully, cause named).
