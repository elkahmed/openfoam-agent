**How each agent used the tools, with the MCP server and Skill**

|  | Claude Code, Haiku 5.5 | Claude Code, Sonnet 5.5 | Codex, GPT-6.2 |
|---|---:|---:|---:|
| runs | 48 | 48 | 16 |
| Skill read | 40 | 32 | 16 |
| check_convergence called | 46 | 38 | 16 |
| solver started in the shell (runs) | 3 | 14 | 0 |
| these runs: solved | 3 | 10 | 0 |
| these runs: false convergence claims | 0 | 4 | 0 |
| solver only through run_solver (runs) | 45 | 34 | 16 |
| these runs: solved | 43 | 34 | 14 |
| these runs: false convergence claims | 0 | 0 | 1 |
| shell calls per run | 3.77 | 2.92 | 7.88 |
| failed tool calls per run | 1.4 | 1.12 | 0 |
| output tokens per run | 5 676 | 2 509 | 2 882 |

From the transcripts. A run counts as "solver started in the shell" if it started simpleFoam, icoFoam or interFoam with a shell command at least once.
