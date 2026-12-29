# OpenFOAM agent: common commands. Requires Docker (image opencfd/openfoam-default:2406).
PY     ?= .venv/bin/python
MODEL  ?= haiku
REPS   ?= 1
JOBS   ?= 3
CONDITIONS ?= baseline mcp mcp_only skill_only

.PHONY: setup image test test-fast server cases studies figures references oracle bench grade archive summary final codex grade-final summary-final clean

setup:            ## create the virtual environment, and link skills/ where Claude Code looks for it
	python3 -m venv .venv && $(PY) -m pip install -q --prefer-binary -r requirements.txt && $(PY) -m pip install -q --no-deps -e .
	@mkdir -p .claude; [ -e .claude/skills ] || ln -s ../skills .claude/skills

image:            ## download the OpenFOAM image
	docker pull opencfd/openfoam-default:2406

test:             ## all tests (Docker tests are skipped if Docker is not running)
	$(PY) -m pytest -q

test-fast:        ## tests that do not need Docker
	$(PY) -m pytest -q -m "not docker"

server:           ## run the MCP server on stdio (normally started by the agent)
	$(PY) -m openfoam_agent.server

cases:            ## rewrite the ready-to-run cases in cases/ from the templates
	$(PY) cases/export.py

studies:          ## run every CFD study (43 cases, about an hour with 6 in parallel)
	$(PY) -m studies.run_studies -j 6

figures:          ## redraw every figure and table from results/studies
	$(PY) -m studies.make_figures

references:       ## reference values for the benchmark grader (needs the studies)
	$(PY) -m benchmark.references

oracle:           ## scripted solutions (must pass) and naive control (must be rejected), graded
	$(PY) -m benchmark.oracle && $(PY) -m benchmark.oracle --naive && \
	$(PY) -m benchmark.grade /private/tmp/openfoam_bench/oracle && \
	$(PY) -m benchmark.summarize --validation /private/tmp/openfoam_bench/oracle

bench:            ## agent runs (uses the Claude account of `claude`): make bench MODEL=haiku REPS=3
	$(PY) -m benchmark.run --model $(MODEL) --conditions $(CONDITIONS) --reps $(REPS) -j $(JOBS)

grade:            ## grade the agent runs of MODEL
	$(PY) -m benchmark.grade /private/tmp/openfoam_bench/$(MODEL)

archive:          ## keep the transcripts, answers and grades of MODEL in results/experiment
	$(PY) -m benchmark.archive /private/tmp/openfoam_bench/$(MODEL)

summary:          ## tables and figures of the agent experiment
	$(PY) -m benchmark.summarize /private/tmp/openfoam_bench/$(MODEL)

FINAL = /private/tmp/openfoam_bench_final
CODEX = /private/tmp/openfoam_bench_codex

final:            ## final experiment: Haiku and Sonnet, alone and with MCP + Skill, 3 runs per task
	$(PY) -m benchmark.run --model haiku --conditions baseline mcp --reps 3 -j $(JOBS) --root $(FINAL)
	$(PY) -m benchmark.run --model sonnet --conditions baseline mcp --reps 3 -j $(JOBS) --root $(FINAL)

codex:            ## Codex pilot (uses the OpenAI account of `codex`): 1 run per task and configuration
	$(PY) -m benchmark.run_codex --conditions baseline mcp --reps 1 -j $(JOBS) --root $(CODEX)

grade-final:      ## grade the final experiment and the Codex pilot
	$(PY) -m benchmark.grade $(FINAL) $(CODEX)

summary-final:    ## tables and figure of the final experiment (results/*/final_models*)
	$(PY) -m benchmark.summarize --models --prefix final "Claude Code, Haiku 5.5=$(FINAL)/haiku" \
	  "Claude Code, Sonnet 5.5=$(FINAL)/sonnet" "Codex, GPT-6.2=$(CODEX)/codex"

clean:            ## remove the simulation cases (results/ is kept)
	rm -rf runs
