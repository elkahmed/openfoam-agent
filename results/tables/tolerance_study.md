**Effect of the residual tolerance on pitzDaily (k-epsilon, 12 225 cells)**

| U (m/s) | residual tol. | iterations | stopped by residualControl | p_in - p_out (m2/s2) | C_p | change of dp, last 10 % | x_r / h | verdict | solver time (s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 0.001 | 283 | yes | -5.4 | 0.108 | 0.0485 | 6.94 | NOT CONVERGED | 20.5 |
| 10 | 1.00e-04 | 373 | yes | -5.39 | 0.108 | 0.00169 | 7.02 | CONVERGED | 26.5 |
| 10 | 1.00e-05 | 5 000 | no | -5.38 | 0.108 | 7.33e-05 | 7.02 | CONVERGED WITH WARNINGS | 276 |
| 15 | 0.001 | 289 | yes | -13.1 | 0.116 | 0.0697 | 7.02 | NOT CONVERGED | 21.2 |
| 15 | 1.00e-04 | 377 | yes | -13.3 | 0.118 | 0.00401 | 7.08 | CONVERGED | 27.3 |
| 15 | 1.00e-05 | 5 000 | no | -13.2 | 0.118 | 3.10e-05 | 7.08 | CONVERGED WITH WARNINGS | 274 |

C_p = (p_out - p_in) / (0.5 U^2). Verdict from check_convergence: residuals, mass conservation, and change of the pressure difference below 1 % over the last 10 % of the iterations.
