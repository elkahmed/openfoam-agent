**Turbulence models, pitzDaily at U = 10 m/s (Re_h = 25 400, 12 225 cells)**

| model | iterations | x_r (m) | x_r / h | difference from measured (%) | C_p | verdict | solver time (s) |
|---|---:|---:|---:|---:|---:|---|---:|
| k-epsilon | 373 | 0.178 | 7.02 | 0.3 | 0.108 | CONVERGED | 26.5 |
| realizable k-epsilon | 308 | 0.208 | 8.17 | 16.8 | 0.115 | CONVERGED | 24.1 |
| RNG k-epsilon | 5 000 | 0.194 | 7.65 | 9.3 | 0.111 | CONVERGED WITH WARNINGS | 281 |
| k-omega SST | 5 000 | 0.2 | 7.88 | 12.5 | 0.113 | CONVERGED WITH WARNINGS | 280 |

Measured: x_r = 7 h for the non-reacting flow at U = 13.3 m/s, Re_h = 22 100 (Pitz & Daily 1983, as reported by Cannon et al. 2001); a positive difference means a longer recirculation than measured. The value is quoted to the nearest step height, so differences below about 7 % are within its precision. These runs are at Re_h = 25 400; the velocity sweep gives x_r / h = 6.96 at Re_h = 19 050 and 7.02 at 25 400, so the difference in Reynolds number does not matter at this precision.
