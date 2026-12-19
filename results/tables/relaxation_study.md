**Under-relaxation at U = 5 m/s (Re_h = 12 700, k-epsilon, residual tolerance 1e-4)**

| relaxation factor | iterations | stopped by residualControl | change of dp, last 10 % | x_r / h | C_p | verdict |
|---|---:|---:|---:|---:|---:|---:|
| 0.9 | 5 000 | no | 0.0514 | 6.88 | 0.0753 | NOT CONVERGED |
| 0.7 | 5 000 | no | 6.72e-04 | 6.87 | 0.0748 | CONVERGED WITH WARNINGS |
| 0.5 | 2 014 | yes | 0.0592 | 6.85 | 0.0766 | NOT CONVERGED |

With the tutorial factor 0.9 the SIMPLE iterations oscillate; 0.7 settles them; with 0.5 the residuals fall below the tolerance while the solution still drifts.
