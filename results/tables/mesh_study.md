**Mesh study, pitzDaily at U = 10 m/s (k-epsilon, residual tolerance 1e-4)**

| refinement | cells | iterations | x_r / h | C_p | y+ lower wall (mean) | y+ lower wall (max) | verdict | solver time (s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.5 | 3 093 | 5 000 | 6.97 | 0.123 | 31.4 | 54.8 | CONVERGED WITH WARNINGS | 65.5 |
| 0.71 | 6 113 | 254 | 6.99 | 0.116 | 22.2 | 38.2 | CONVERGED | 8.7 |
| 1 | 12 225 | 373 | 7.02 | 0.108 | 15 | 26.1 | CONVERGED | 26.5 |
| 1.41 | 24 170 | 5 000 | 6.99 | 0.0973 | 9.87 | 17.3 | CONVERGED WITH WARNINGS | 550 |
| 2 | 48 900 | 5 000 | 6.93 | 0.085 | 5.09 | 11.7 | CONVERGED WITH WARNINGS | 907 |

Mesh refinement: factor on the number of cells in each direction (same grading). x_r/h: no grid convergence on the three finest meshes (R = 2.31, divergent); spread 1.2 % over these meshes. C_p: no grid convergence on the three finest meshes (R = 1.17, divergent); spread 26.8 % over these meshes. The first-cell y+ falls from about 30 to 5 with refinement: the wall functions change regime, so the meshes do not form an asymptotic sequence.
