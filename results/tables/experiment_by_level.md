**Agent benchmark per level (haiku)**

| level | agent | runs | success rate | mean score | false convergence claims | wall time (s) | cost (USD) |
|---|---|---:|---:|---:|---:|---:|---:|
| L1 | Claude Code alone | 9 | 0.333 | 0.759 | 6 | 84.1 | 0.0126 |
| L1 | Claude Code + MCP + Skill | 9 | 1 | 1 | 0 | 79.1 | 0.00755 |
| L2 | Claude Code alone | 9 | 0 | 0.717 | 6 | 275 | 0.0329 |
| L2 | Claude Code + MCP + Skill | 9 | 0.889 | 0.988 | 0 | 598 | 0.0145 |
| L3 | Claude Code alone | 18 | 0.167 | 0.73 | 15 | 76.3 | 0.0129 |
| L3 | Claude Code + MCP + Skill | 18 | 0.944 | 0.992 | 0 | 109 | 0.0109 |
| all | Claude Code alone | 36 | 0.167 | 0.734 | 27 | 128 | 0.0178 |
| all | Claude Code + MCP + Skill | 36 | 0.944 | 0.993 | 0 | 224 | 0.011 |

All tasks: 34/36 runs solved with the MCP server and Skill against 6/36 without (two-sided Fisher exact test p = 8.7e-12); false convergence claims 0/36 against 27/36 (p = 4e-12). The runs of one task are not independent, so per task: the MCP server and Skill do better on 10 of 12 tasks, worse on 0 and equally on 2 (two-sided sign test p = 0.002); they give fewer false convergence claims on 9 tasks, more on 0 and as many on 3 (p = 0.0039).
