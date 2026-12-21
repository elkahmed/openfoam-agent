**The converged result depends on the relaxation factor (U = 10 m/s, k-epsilon, 12 225 cells, 8 000 iterations)**

| relaxation factor of U | iterations | x_r / h | C_p | C_p vs reference (%) | verdict |
|---|---:|---|---|---|---|
| 0.5 | 8 000 | 7.028 | 0.10636 | -1.34 | CONVERGED WITH WARNINGS |
| 0.7 | 8 000 | 7.025 | 0.10702 | -0.73 | CONVERGED WITH WARNINGS |
| 0.8 | 8 000 | 7.024 | 0.10731 | -0.46 | CONVERGED WITH WARNINGS |
| 0.9 | 8 000 | 7.024 | 0.10757 | -0.22 | CONVERGED WITH WARNINGS |
| 0.9, tolerance 0.0001 (reference) | 373 | 7.019 | 0.10781 | 0 | CONVERGED |

The reattachment length changes by less than 0.1 %; the pressure-rise coefficient falls by about 0.3 % for each 0.1 removed from the factor.
