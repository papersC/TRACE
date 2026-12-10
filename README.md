# TRACE

Prototype, synthetic-cohort generator and experiment code for the paper

> N. Siyam, O. Alqaryouti, M. Akoub, T. Alrawashdeh and K. Almi'ani,
> **"TRACE: An Agentic AI and Blockchain Framework for Verifiable Contribution
> Attribution in Team Projects and Co-Authored Research"**, *Frontiers in
> Artificial Intelligence*, 2026 (submitted). Volume, article number and DOI: *to be added*.

TRACE (Trustworthy Recording and Attribution of Contributions in Education) turns process
evidence from repositories, documents, reviews and issue trackers into explainable
contribution shares, integrity alerts and suggested CRediT roles, and anchors Merkle-batched
hashes of the evidence, artefact version lineage, CRediT endorsements and GenAI-use
disclosures on an EVM ledger without putting personal data on-chain.

The agent core is deterministic Python (NumPy, SciPy). No large language model is used to
compute any score; LLM explanation drafting is described in the paper but not part of this code.

## Repository layout

```
contracts/
  TraceRegistry.sol      projects, members, supervisors, authorised agent signers
  ProvenanceAnchor.sol   epoch Merkle roots, artefact version graph, on-chain Merkle verifier,
                         per-event anchoring (comparison baseline only)
  CreditAttestation.sol  CRediT roles as a 14-bit mask; claim / endorse / dispute
  AIDisclosure.sol       GenAI-use labels (8-bit usage mask) per artefact
src/traceattr/
  provenance.py   canonical JSON, salted keccak256 pseudonyms, double-hashed leaves,
                  sorted-pair Merkle trees and proofs (compatible with the on-chain verifier)
  codegen.py      synthetic code lines with a coding style; style features and divergence D_k
  generator.py    cohort generator (Table 5): real git repositories via `git fast-import`,
                  platform log (session telemetry, document revisions, reviews, issues,
                  disclosures) and a separate ground-truth file the agents never read
  agents.py       Collector (git log --numstat, git log -p -U0 -w, git blame), Integrity
                  (burst / style / history rules), Attribution (NNLS calibration, shares,
                  free-rider rule) and CRediT role suggestion
  chain.py        solc 0.8.24 compilation (optimiser 200 runs, EVM cancun) and deployment to
                  an in-process EVM (py-evm via eth-tester and web3.py)
  evaluation.py   MAE / RMSE with group-bootstrap CI, within-group Spearman, P/R/F1
  experiments.py  experiment drivers for RQ1-RQ5 (attribution, ablations, sensitivity,
                  alerts, roles, gas, cohort anchoring, lifecycle cost, tamper trials,
                  access-control tests, throughput)
scripts/
  run_experiments.py   generate cohorts and run every experiment -> results/*.csv|json
  build_tables.py      results -> paper/tables/*.tex (data rows of Tables 6-11)
  build_figures.py     results -> paper/figures/Figure3..6 (same names as the manuscript)
tests/            unit tests: Merkle proofs, substantive filter, style divergence, NNLS,
                  alert rules, contract access control and on-chain verification
results/          all generated result files (small; committed)
paper/            generated table rows and figures
```

## Data

No external data is used. The cohort is synthetic and fully determined by the seed
(20261018): `make experiments` writes 4 cohorts x 120 groups (sigma = 0.10, 0.30, 0.50, 0.70)
to `data/cohort/` (about 360 MB of git repositories and JSON logs; git-ignored). Each group
directory holds `repo/` (a genuine git repository), `platform.json` (what the agents read)
and `truth.json` (ground truth, used only for scoring). Rebuilding the cohort reproduces the
same commit hashes and therefore the same results.

The pseudonymisation salt in `experiments.py` is a fixed, public demo value so that runs are
reproducible. A deployment must use a secret, institution-held salt (preferably per project).

## Reproducing the paper

Requirements: Linux, Python 3.11+ (tested with 3.13.5), git 2.40+ (tested with 2.47.3),
`make` (optional; `reproduce.sh` does not need it). On first use `py-solc-x` downloads the solc 0.8.24 binary (internet access needed).

```bash
./reproduce.sh            # venv, cohorts, experiments, tables, figures, tests (same as `make all`)
WORKERS=2 CORES=0-1 ./reproduce.sh         # limit parallelism on a shared machine
make all WORKERS=2 CORES=0-1               # same via make
make paper PAPER_DIR=/path/to/manuscript   # copy the generated figures into the LaTeX project
```

The whole pipeline takes about 3-6 minutes with 4 cores. Cohort generation and the
sensitivity analyses use `WORKERS` processes (default 4) pinned to `CORES` with `taskset`;
the main-cohort agent run is sequential so that per-team timings are not contended.

### What is deterministic

Every attribution, alert, role, gas and tamper-detection number is deterministic for a
given seed and software versions. Wall-clock quantities (agent time per team, off-chain
throughput, local EVM execution time, Merkle-tree benchmark) depend on the machine and its
load, and will differ between runs.

## Mapping to the paper

| Paper | Result file | Producer |
|---|---|---|
| Section 4 cohort statistics | `results/cohort.json` | `run_experiments.py` |
| Table 6, Figure 3 (RQ1, RQ2) | `results/attribution.csv`, `results/weights.json`, `results/member_shares.csv` | `experiments.attribution` |
| Figure 4 (sensitivity to sigma) | `results/sensitivity.csv` | `experiments.attribution` per cohort |
| Table 7, Figure 5 (RQ3) | `results/alerts.json`, `results/threshold_sweep.csv` | `experiments.alert_eval`, `role_eval` |
| Table 8, Figure 6 (RQ4) | `results/gas_units.json` | `experiments.measure_unit_gas` |
| Tables 9-10 | `results/anchoring.json`, `results/lifecycle.csv` | `experiments.anchor_cohort`, `lifecycle` |
| Table 11 and access control (RQ5) | `results/tamper.csv`, `results/access_control.csv` | `experiments.tamper_trials`, `access_control_tests` |

## Modelling choices not fixed by the paper

The paper specifies the generative model in Table 5. Choices it leaves open are fixed here
and documented in the code: code effort is split into sessions of Gamma(2, 0.3) hours
(mean 0.6 h) and document effort into sessions of mean 0.8 h; the editor-session duration of a
genuine or GenAI-assisted commit equals its genuine effort time; 15% of a commit's changed
lines are deletions of existing lines; cosmetic commits re-indent or add trailing whitespace
to 5-30 lines; generated files have 300-1,500 lines (padders commit 2-5, other members one
with probability 0.15); boilerplate pastes and outsourced drops take 2-10 and 3-20 editor
minutes; outsourced, cosmetic, generated and paste commits carry no ground-truth effort; the
30 calibration groups are a seeded random draw; style divergence averages over the feature
groups observed in both the profile and the commit.

## License

MIT (see `LICENSE`).
