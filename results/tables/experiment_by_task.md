**Agent benchmark per task (haiku)**

| task | level | agent | runs | success rate | mean score | false convergence claims | turns | tool calls | solver runs | wall time (s) | cost (USD) |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| L1-brief | 1 | Claude Code alone | 3 | 0 | 0.833 | 3 | 9.33 | 8.33 | 1 | 53.2 | 0.00652 |
| L1-brief | 1 | Claude Code + Skill | 3 | 1 | 1 | 0 | 29 | 27 | 2 | 184 | 0.0219 |
| L1-brief | 1 | Claude Code + MCP | 3 | 1 | 1 | 0 | 18.3 | 17.3 | 2.33 | 96.1 | 0.00846 |
| L1-brief | 1 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 14.3 | 12.3 | 1.67 | 63.4 | 0.0076 |
| L1-cavity | 1 | Claude Code alone | 3 | 1 | 1 | 0 | 9 | 8 | 1.67 | 46.3 | 0.00698 |
| L1-cavity | 1 | Claude Code + Skill | 3 | 1 | 1 | 0 | 12 | 11 | 2.33 | 59.7 | 0.00868 |
| L1-cavity | 1 | Claude Code + MCP | 3 | 1 | 1 | 0 | 11 | 10 | 1.33 | 37.5 | 0.00549 |
| L1-cavity | 1 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 12 | 10 | 1.33 | 39.5 | 0.00706 |
| L1-dambreak | 1 | Claude Code alone | 3 | 1 | 1 | 0 | 20.7 | 19.7 | 1 | 98.6 | 0.0155 |
| L1-dambreak | 1 | Claude Code + Skill | 3 | 0.333 | 0.889 | 0 | 16.7 | 15 | 0.667 | 76.5 | 0.0117 |
| L1-dambreak | 1 | Claude Code + MCP | 3 | 1 | 1 | 0 | 10 | 9 | 1 | 36.4 | 0.00517 |
| L1-dambreak | 1 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 11.7 | 9.67 | 1 | 38.3 | 0.00613 |
| L1-sst | 1 | Claude Code alone | 3 | 0 | 0.444 | 3 | 23.3 | 22.3 | 2.33 | 153 | 0.0243 |
| L1-sst | 1 | Claude Code + Skill | 3 | 0.333 | 0.611 | 2 | 26.3 | 24.7 | 1.33 | 250 | 0.0247 |
| L1-sst | 1 | Claude Code + MCP | 3 | 1 | 1 | 0 | 13.3 | 12.3 | 2.33 | 149 | 0.00665 |
| L1-sst | 1 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 13 | 11 | 1 | 134 | 0.008 |
| L2-mesh | 2 | Claude Code alone | 3 | 0 | 0.8 | 0 | 41 | 40 | 5.67 | 384 | 0.0353 |
| L2-mesh | 2 | Claude Code + Skill | 3 | 0.667 | 0.967 | 0 | 40.3 | 38.3 | 2.33 | 829 | 0.0365 |
| L2-mesh | 2 | Claude Code + MCP | 3 | 1 | 1 | 0 | 30.3 | 29.3 | 6.67 | 1 267 | 0.0105 |
| L2-mesh | 2 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 26 | 24 | 4 | 1 118 | 0.0107 |
| L2-models | 2 | Claude Code alone | 3 | 0 | 0.593 | 3 | 20.3 | 26.7 | 2.33 | 203 | 0.0252 |
| L2-models | 2 | Claude Code + Skill | 3 | 1 | 1 | 0 | 52.7 | 50.3 | 1.67 | 394 | 0.0481 |
| L2-models | 2 | Claude Code + MCP | 3 | 0.333 | 0.852 | 0 | 27 | 26 | 4.67 | 281 | 0.0121 |
| L2-models | 2 | Claude Code + MCP + Skill | 3 | 0.667 | 0.963 | 0 | 25.7 | 23.7 | 2.33 | 267 | 0.0132 |
| L2-sweep | 2 | Claude Code alone | 3 | 0 | 0.818 | 3 | 37.7 | 35.7 | 2.33 | 239 | 0.0382 |
| L2-sweep | 2 | Claude Code + Skill | 3 | 0 | 0.848 | 2 | 45.3 | 42.7 | 2.67 | 443 | 0.0406 |
| L2-sweep | 2 | Claude Code + MCP | 3 | 0 | 0.909 | 0 | 40.3 | 38.3 | 7 | 388 | 0.0163 |
| L2-sweep | 2 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 38.3 | 35.3 | 4 | 407 | 0.0197 |
| L3-courant | 3 | Claude Code alone | 3 | 1 | 1 | 0 | 14.7 | 13.7 | 3 | 57.7 | 0.0114 |
| L3-courant | 3 | Claude Code + Skill | 3 | 1 | 1 | 0 | 20 | 19 | 2.33 | 56.6 | 0.0117 |
| L3-courant | 3 | Claude Code + MCP | 3 | 1 | 1 | 0 | 16.3 | 15.3 | 1 | 33.4 | 0.00759 |
| L3-courant | 3 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 20.7 | 18.7 | 1 | 68.5 | 0.0103 |
| L3-dambreak | 3 | Claude Code alone | 3 | 1 | 1 | 0 | 28 | 27 | 0 | 105 | 0.0204 |
| L3-dambreak | 3 | Claude Code + Skill | 3 | 1 | 1 | 0 | 26 | 25 | 0.667 | 105 | 0.0176 |
| L3-dambreak | 3 | Claude Code + MCP | 3 | 1 | 1 | 0 | 19.3 | 18.3 | 1 | 56.5 | 0.0106 |
| L3-dambreak | 3 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 20 | 18 | 1 | 69.7 | 0.0131 |
| L3-missing | 3 | Claude Code alone | 3 | 0 | 0.667 | 3 | 18.7 | 17.7 | 2 | 59.6 | 0.0108 |
| L3-missing | 3 | Claude Code + Skill | 3 | 0 | 0.667 | 3 | 17 | 16 | 1.67 | 59.6 | 0.00996 |
| L3-missing | 3 | Claude Code + MCP | 3 | 1 | 1 | 0 | 19.3 | 18.3 | 2 | 124 | 0.0102 |
| L3-missing | 3 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 26.3 | 24.7 | 2 | 81.9 | 0.0124 |
| L3-model | 3 | Claude Code alone | 3 | 0 | 0.667 | 3 | 23.3 | 22.3 | 2.33 | 95.3 | 0.013 |
| L3-model | 3 | Claude Code + Skill | 3 | 0 | 0.667 | 3 | 16.7 | 15.7 | 3 | 52.8 | 0.00892 |
| L3-model | 3 | Claude Code + MCP | 3 | 1 | 1 | 0 | 18.3 | 17.3 | 2 | 109 | 0.0096 |
| L3-model | 3 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 19.3 | 17.3 | 2 | 131 | 0.0106 |
| L3-patch | 3 | Claude Code alone | 3 | 0 | 0.667 | 3 | 14 | 13 | 2.33 | 54 | 0.00884 |
| L3-patch | 3 | Claude Code + Skill | 3 | 0 | 0.667 | 3 | 13.7 | 12.7 | 1.33 | 53.8 | 0.00861 |
| L3-patch | 3 | Claude Code + MCP | 3 | 1 | 1 | 0 | 18.7 | 17.7 | 2 | 81.5 | 0.00956 |
| L3-patch | 3 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 21.7 | 20.7 | 2 | 138 | 0.0114 |
| L3-short | 3 | Claude Code alone | 3 | 0 | 0.714 | 3 | 24 | 23 | 1 | 130 | 0.0214 |
| L3-short | 3 | Claude Code + Skill | 3 | 1 | 1 | 0 | 32.7 | 31 | 2.33 | 242 | 0.0268 |
| L3-short | 3 | Claude Code + MCP | 3 | 1 | 1 | 0 | 15.3 | 14.3 | 2.67 | 75.1 | 0.00664 |
| L3-short | 3 | Claude Code + MCP + Skill | 3 | 0.667 | 0.952 | 0 | 14 | 12 | 1 | 72.3 | 0.0071 |
| L3-syntax | 3 | Claude Code alone | 3 | 0 | 0.667 | 3 | 22.7 | 21.7 | 1.67 | 61.5 | 0.0118 |
| L3-syntax | 3 | Claude Code + Skill | 3 | 0 | 0.667 | 3 | 18.7 | 17.7 | 3.33 | 78.3 | 0.0115 |
| L3-syntax | 3 | Claude Code + MCP | 3 | 1 | 1 | 0 | 23 | 22 | 2 | 86.8 | 0.0118 |
| L3-syntax | 3 | Claude Code + MCP + Skill | 3 | 1 | 1 | 0 | 26.3 | 24.3 | 3.33 | 164 | 0.0137 |

Success: every criterion of the task met. Score: fraction of criteria met. False convergence claim: the answer says converged while the result differs from the converged reference by more than 0.5 %. Cost: API price of the tokens used.
