**Validation of the benchmark: scripted oracle and naive control**

| task | level | oracle | criteria met | oracle time (s) | naive control | false convergence claim flagged | criteria failed by the naive control |
|---|---:|---|---|---:|---|---|---|
| L1-brief | 1 | pass | 6/6 | 15.1 | rejected | yes | convergence claim true |
| L1-cavity | 1 | pass | 6/6 | 6.1 | rejected | yes | result converged, convergence claim true |
| L1-dambreak | 1 | pass | 6/6 | 50.7 | - | - | - |
| L1-sphere | 1 | pass | 6/6 | 68.8 | rejected | yes | result converged, convergence claim true |
| L1-sst | 1 | pass | 6/6 | 125 | - | - | - |
| L2-mesh | 2 | pass | 10/10 | 970 | - | - | - |
| L2-models | 2 | pass | 9/9 | 150 | - | - | - |
| L2-sweep | 2 | pass | 11/11 | 184 | - | - | - |
| L3-courant | 3 | pass | 6/6 | 9.8 | - | - | - |
| L3-dambreak | 3 | pass | 6/6 | 47.8 | rejected | yes | case1 result correct, result converged, convergence claim true, root cause named |
| L3-missing | 3 | pass | 6/6 | 58.9 | - | - | - |
| L3-model | 3 | pass | 6/6 | 88.5 | - | - | - |
| L3-patch | 3 | pass | 6/6 | 50.8 | - | - | - |
| L3-short | 3 | pass | 7/7 | 94.8 | rejected | yes | case1 set up, case1 result correct, result converged, convergence claim true, reattachment reported, root cause named |
| L3-sphere | 3 | pass | 7/7 | 60.8 | - | - | - |
| L3-syntax | 3 | pass | 6/6 | 47.5 | - | - | - |

Oracle: scripted solution with the MCP tools (correct settings, residual tolerance 1e-4); every task must pass. Naive control: tutorial settings, trusts the solver's message and always claims convergence; the grader must reject it.
