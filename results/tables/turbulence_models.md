**Turbulence models, pitzDaily at U = 10 m/s (Re_h = 25 400, 12 225 cells)**

| model | iterations | x_r (m) | x_r / h | C_p | verdict | solver time (s) |
|---|---:|---:|---:|---:|---:|---:|
| k-epsilon | 373 | 0.178 | 7.02 | 0.108 | CONVERGED | 26.5 |
| realizable k-epsilon | 308 | 0.208 | 8.17 | 0.115 | CONVERGED | 24.1 |
| RNG k-epsilon | 5 000 | 0.194 | 7.65 | 0.111 | CONVERGED WITH WARNINGS | 281 |
| k-omega SST | 5 000 | 0.2 | 7.88 | 0.113 | CONVERGED WITH WARNINGS | 280 |
