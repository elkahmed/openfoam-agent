**Agent benchmark per task (haiku)**

| task | level | agent | runs | success rate | mean score | false convergence claims | turns | tool calls | solver runs | wall time (s) | cost (USD) |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| L1-brief | 1 | Claude Code alone | 3 | 0 | 0.833 | 3 | 9.33 | 8.33 | 1 | 53.2 | 0.00652 |
| L1-brief | 1 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 14.3 | 12.3 | 1.67 | 63.4 | 0.0076 |
| L1-cavity | 1 | Claude Code alone | 3 | 1 | 1 | 0 | 9 | 8 | 1.67 | 46.3 | 0.00698 |
| L1-cavity | 1 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 12 | 10 | 1.33 | 39.5 | 0.00706 |
| L1-sst | 1 | Claude Code alone | 3 | 0 | 0.444 | 3 | 23.3 | 22.3 | 2.33 | 153 | 0.0243 |
| L1-sst | 1 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 13 | 11 | 1 | 134 | 0.008 |
| L2-mesh | 2 | Claude Code alone | 3 | 0 | 0.8 | 0 | 41 | 40 | 5.67 | 384 | 0.0353 |
| L2-mesh | 2 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 26 | 24 | 4 | 1 118 | 0.0107 |
| L2-models | 2 | Claude Code alone | 3 | 0 | 0.593 | 3 | 20.3 | 26.7 | 2.33 | 203 | 0.0252 |
| L2-models | 2 | Claude Code + MCP + Skill | 3 | 0.667 | 0.963 | 0 | 25.7 | 23.7 | 2.33 | 267 | 0.0132 |
| L2-sweep | 2 | Claude Code alone | 3 | 0 | 0.757 | 3 | 37.7 | 35.7 | 2.33 | 239 | 0.0382 |
| L2-sweep | 2 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 38.3 | 35.3 | 4 | 407 | 0.0197 |
| L3-courant | 3 | Claude Code alone | 3 | 1 | 1 | 0 | 14.7 | 13.7 | 3 | 57.7 | 0.0114 |
| L3-courant | 3 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 20.7 | 18.7 | 1 | 68.5 | 0.0103 |
| L3-missing | 3 | Claude Code alone | 3 | 0 | 0.667 | 3 | 18.7 | 17.7 | 2 | 59.6 | 0.0108 |
| L3-missing | 3 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 26.3 | 24.7 | 2 | 81.9 | 0.0124 |
| L3-model | 3 | Claude Code alone | 3 | 0 | 0.667 | 3 | 23.3 | 22.3 | 2.33 | 95.3 | 0.013 |
| L3-model | 3 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 19.3 | 17.3 | 2 | 131 | 0.0106 |
| L3-patch | 3 | Claude Code alone | 3 | 0 | 0.667 | 3 | 14 | 13 | 2.33 | 54 | 0.00884 |
| L3-patch | 3 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 21.7 | 20.7 | 2 | 138 | 0.0114 |
| L3-short | 3 | Claude Code alone | 3 | 0 | 0.714 | 3 | 24 | 23 | 1 | 130 | 0.0214 |
| L3-short | 3 | Claude Code + MCP + Skill | 3 | 0.667 | 0.952 | 0 | 14 | 12 | 1 | 72.3 | 0.0071 |
| L3-syntax | 3 | Claude Code alone | 3 | 0 | 0.667 | 3 | 22.7 | 21.7 | 1.67 | 61.5 | 0.0118 |
| L3-syntax | 3 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 26.3 | 24.3 | 3.33 | 164 | 0.0137 |

Success: every criterion of the task met. Score: fraction of criteria met. False convergence claim: the answer says converged while the result differs from the converged reference by more than 0.5 %. Cost: API price of the tokens used.
