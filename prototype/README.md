# Prototype: OpenFOAM tool layer (no LLM yet)

Requirements: Docker Desktop running, Python 3 with numpy + matplotlib.

```bash
docker pull opencfd/openfoam-default:2406   # once (~1-2 GB)
python3 run_demo.py 10 15                   # pitzDaily at 10 and 15 m/s (~25 s each)
python3 plot_results.py                     # figures in runs/figures/, reattachment length
```

- `foam_tools.py`: one function per tool from the brief (`create_case`, `inspect_case`,
  `modify_case`, `generate_mesh`, `run_solver`, `analyze_log`, `check_mass_balance`).
  Each returns plain Python data, ready to be exposed to an LLM (function calling or MCP).
- `runs/summary.json`: results of the last study (convergence, residuals, mass balance, reattachment).

Results obtained on 2026-11-04 (OpenFOAM v2406, 12,225 cells, k-epsilon):

| Inlet | Converged in | Mass imbalance | Reattachment x_r | x_r / h |
|-------|--------------|----------------|------------------|---------|
| 10 m/s | 281 iterations | 0.0012 % | 0.176 m | 6.93 |
| 15 m/s | 288 iterations | 0.0013 % | 0.181 m | 7.14 |

Note: the image entrypoint changes to `$HOME`, so `docker run -w` is ignored;
`foam_tools._foam` runs `cd /runs/<case> && ...` instead.
