PYTHON ?= python3
DEMOS := 01-multi-agent-handoff 02-mcp-tool-contracts 03-eval-guardrails

.PHONY: all run test eval

all: test run

run:
	@for d in $(DEMOS); do printf "\n=== %s ===\n" $$d; (cd $$d && $(PYTHON) run.py) || exit 1; done

test:
	@for d in $(DEMOS); do printf "\n=== %s tests ===\n" $$d; (cd $$d && $(PYTHON) -m unittest discover -s tests) || exit 1; done

eval:
	cd 03-eval-guardrails && $(PYTHON) run.py --report reports/eval.md --json reports/eval.json
