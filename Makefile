# Reproduce every number, table and figure of Section 5 of the paper.
#   make all                          venv + cohorts + experiments + tables + figures + tests
#   make paper PAPER_DIR=/path/to/overleaf   copy generated figures into the manuscript
PY      ?= .venv/bin/python
WORKERS ?= 4
CORES   ?= 0-3
RUN     := $(shell command -v taskset >/dev/null && echo taskset -c $(CORES))
PAPER_DIR ?=

.PHONY: all setup experiments tables figures test paper clean

all: setup experiments tables figures test

setup: .venv/.done
.venv/.done: requirements.txt
	python3 -m venv .venv
	.venv/bin/pip install -q -r requirements.txt
	touch $@

experiments: setup
	$(RUN) $(PY) scripts/run_experiments.py --workers $(WORKERS)

tables: setup
	$(PY) scripts/build_tables.py

figures: setup
	$(PY) scripts/build_figures.py

test: setup
	$(RUN) $(PY) -m pytest -q tests

paper: figures
	@test -n "$(PAPER_DIR)" || (echo "set PAPER_DIR=..." && exit 1)
	cp paper/figures/Figure3_attribution_accuracy.png paper/figures/Figure4_sensitivity.png \
	   paper/figures/Figure5_alert_threshold.png paper/figures/Figure6_gas.png $(PAPER_DIR)/figures/

clean:
	rm -rf data
