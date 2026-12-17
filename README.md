# OpenFOAM Agent – LLM agent for automated CFD simulation

SJTU-SPEIT ICE7902P (Advanced ICT Project 2), Project 8, supervised by Prof. Helin Gong.

Team: Ahmed EL KHOULY, Alexandre Fakhfakh, Johan Coulon, Yanis Rabia.

## Goal

From a request in natural language (for example "run pitzDaily at 15 m/s and check convergence"),
a general-purpose LLM agent (Claude Code, Codex, ...) prepares, runs and checks an OpenFOAM
simulation, then writes a short report. We develop:

- an **MCP server** that gives the agent OpenFOAM tools (inspect case, set boundary conditions,
  mesh, solve, analyse residuals, check mass balance, export results);
- a **Skill** (`SKILL.md`) describing the CFD workflow and the automatic checks;
- a **benchmark** with three levels (valid case, parameter study, broken cases to diagnose).

## Status

- Done: Python tool layer running OpenFOAM v2406 in Docker, tested on pitzDaily (results below).
- In progress: MCP server exposing these tools to the agent, then the Skill and the benchmark.

My part: Docker setup, the Python tools in `prototype/`, and the MCP server.

## Repository

- `OpenFOAM_Agent_English.pdf`: project brief.
- `prototype/`: first tool layer in Python (no LLM yet) and first results on pitzDaily.
  See [prototype/README.md](prototype/README.md).

## First results (OpenFOAM v2406, pitzDaily, k-epsilon)

| Inlet | Converged in | Mass imbalance | Reattachment x_r / h |
|-------|--------------|----------------|----------------------|
| 10 m/s | 281 iterations | 0.0012 % | 6.93 |
| 15 m/s | 288 iterations | 0.0013 % | 7.14 |

![Velocity field](prototype/runs/figures/field.png)
