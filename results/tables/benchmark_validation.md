**Validation of the benchmark: scripted oracle and naive control**

| task | level | oracle | criteria met | oracle time (s) | naive control | false convergence claim flagged | criteria failed by the naive control |
|---|---:|---|---|---:|---|---|---|
| L1-brief | 1 | pass | 6/6 | 25.8 | rejected | yes | convergence claim true |
| L1-cavity | 1 | pass | 5/5 | 4.8 | rejected | yes | convergence claim true |
| L1-sst | 1 | pass | 5/5 | 227 | - | - | - |
| L2-mesh | 2 | pass | 9/9 | 706 | - | - | - |
| L2-models | 2 | pass | 8/8 | 239 | - | - | - |
| L2-sweep | 2 | pass | 10/10 | 249 | - | - | - |
| L3-courant | 3 | pass | 5/5 | 3.3 | - | - | - |
| L3-missing | 3 | pass | 5/5 | 23.1 | - | - | - |
| L3-model | 3 | pass | 5/5 | 26.7 | - | - | - |
| L3-patch | 3 | pass | 5/5 | 24.1 | - | - | - |
| L3-short | 3 | pass | 6/6 | 14.3 | rejected | yes | case1 set up, case1 result correct, convergence claim true, reattachment reported, root cause named |
| L3-syntax | 3 | pass | 5/5 | 22.6 | - | - | - |

Oracle: scripted solution with the MCP tools (correct settings, residual tolerance 1e-4); every task must pass. Naive control: tutorial settings, trusts the solver's message and always claims convergence; the grader must reject it.
