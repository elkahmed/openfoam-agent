**Agent benchmark per level (haiku)**

| level | agent | runs | success rate | mean score | false convergence claims | wall time (s) | cost (USD) |
|---|---|---:|---:|---:|---:|---:|---:|
| L1 | Claude Code alone | 12 | 0.5 | 0.819 | 6 | 87.7 | 0.0133 |
| L1 | Claude Code + Skill | 12 | 0.667 | 0.875 | 2 | 143 | 0.0167 |
| L1 | Claude Code + MCP | 12 | 1 | 1 | 0 | 79.6 | 0.00644 |
| L1 | Claude Code + MCP + Skill | 12 | 1 | 1 | 0 | 68.9 | 0.0072 |
| L2 | Claude Code alone | 9 | 0 | 0.717 | 6 | 275 | 0.0329 |
| L2 | Claude Code + Skill | 9 | 0.556 | 0.938 | 2 | 555 | 0.0417 |
| L2 | Claude Code + MCP | 9 | 0.444 | 0.92 | 0 | 646 | 0.013 |
| L2 | Claude Code + MCP + Skill | 9 | 0.889 | 0.988 | 0 | 598 | 0.0145 |
| L3 | Claude Code alone | 21 | 0.286 | 0.769 | 15 | 80.4 | 0.0139 |
| L3 | Claude Code + Skill | 21 | 0.429 | 0.81 | 12 | 92.6 | 0.0136 |
| L3 | Claude Code + MCP | 21 | 1 | 1 | 0 | 81 | 0.00943 |
| L3 | Claude Code + MCP + Skill | 21 | 0.952 | 0.993 | 0 | 104 | 0.0112 |
| all | Claude Code alone | 42 | 0.286 | 0.772 | 27 | 124 | 0.0178 |
| all | Claude Code + Skill | 42 | 0.524 | 0.856 | 16 | 206 | 0.0205 |
| all | Claude Code + MCP | 42 | 0.881 | 0.983 | 0 | 202 | 0.00934 |
| all | Claude Code + MCP + Skill | 42 | 0.952 | 0.994 | 0 | 200 | 0.0108 |

All tasks: 40/42 runs solved with the MCP server and Skill against 12/42 for Claude Code alone (two-sided Fisher exact test p = 1.2e-10); false convergence claims 0/42 against 27/42 (p = 2.6e-11). The runs of one task are not independent, so per task: the MCP server and Skill do better on 10 of 14 tasks, worse on 0 and equally on 4 (two-sided sign test p = 0.002); they give fewer false convergence claims on 9 tasks, more on 0 and as many on 5 (p = 0.0039).
