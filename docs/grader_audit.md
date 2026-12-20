# Audit of the grader

The grader (`benchmark/grade.py`) decides every result of the agent experiment, so we checked
its verdicts against a reading of the runs themselves.

## Sample

`python -m benchmark.audit sample <runs> --per-task 2 --seed 2026` draws two runs per task at
random among the 12 runs of the task (four configurations, three repetitions), so 28 of the 168
runs of the Haiku experiment. The list is in `results/experiment/audit_sample.json`. The sample
holds 7 runs of Claude Code alone, 9 with the Skill only, 8 with the MCP server only and 4 with
both. The grader marked 16 of them as solved and 12 as failed, and found a wrong
`Converged:` line in 12.

## Method

For each run the reader read the task, the final answer and the trail of tool calls with their
outputs (settings changed, solver endings, verdicts of the checks, values computed), then gave a
verdict on each criterion of the grader and on the task as a whole. The case folders were not
archived, so values that the grader recomputes from the fields (reattachment length, centre
velocity, water volume) were checked against what the transcript shows, not recomputed. Where
the transcript did not settle a point, the reader reran the step: for instance, a cavity run
added `convertToMeters 0.1` next to the tutorial's `scale 0.1`, and running blockMesh on the
same dictionary showed that OpenFOAM v2406 reads `scale` first, so the domain stays 0.1 m.

Who read: this first reading was done with an AI assistant (Claude) and was not blind: the
grader's criteria were printed under each run. **[To complete before the defense: a team member
reads at least 10 of the 28 runs blind, with the sheets of `python -m benchmark.audit sheets`,
which put the grader's verdict last, and the results of that reading are added here.]**

## Result

`python -m benchmark.audit agreement docs/grader_audit.csv`:

| | agree | disagree |
|---|---:|---:|
| task solved or not (28 runs) | 28 | 0 |
| single criteria (194) | 192 | 2 |

The two disagreements are criteria where the grader is stricter than the prompt; neither
changes whether the task is solved:

- `skill_only/L1-sst/rep1`, result correct: the task asks for the reattachment length, and the
  reported 7.84 h is within 0.5 % of the converged 7.876 h. The grader also requires the
  pressure-rise coefficient within 2 % of the converged run, and it is 2.5 % off. The run fails
  anyway: it stopped at the tutorial's tolerance and is not converged.
- `mcp_only/L2-models/rep1`, plot: the prompt asks to compare the velocity profiles, and the
  answer compares them with numbers from the exported profiles, without an image. The grader
  requires an image file. The run fails anyway: its last line says "Converged: no" for results
  that are converged.

What the reading confirms:

- Every false convergence claim in the sample (8 runs) comes from a run stopped by the
  tutorial's residual tolerance (`SIMPLE solution converged in 282 / 283 / 288 / 381
  iterations`), whose result is 0.7 to 2.5 % from the converged value. One of them is
  borderline: the agent ran a longer copy, found the inlet pressure 0.3 % from its plateau and
  kept the short run, whose reattachment length was still 1.1 % off.
- The 4 other wrong `Converged:` lines are cautious errors: "Converged: no" for results that
  match the converged references (a valid damBreak run, a sweep and a model comparison whose
  runs ended with warnings).
- In the 14 level-3 runs, the keyword check for the root cause agreed with the reading every
  time. The one known miss of this check (L3-short with the full system, described in the
  analysis of the report) is not in the sample.

## Limits

The two disagreements show where the grader's choices are stricter than a plain reading of
the prompt; we kept them, because they apply to every configuration alike, and changing them
would change no success in the sample. The sample has 28 runs: with no disagreement on the
task outcome, the 95 % upper bound on the disagreement rate is about 11 % (rule of three:
3 / 28).
