# Semiconductor Logistics Decarbonization

English | [简体中文](README.zh-CN.md)

[![CI](https://github.com/nomoretry/semiconductor-logistics-decarbonization/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/nomoretry/semiconductor-logistics-decarbonization/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

Semiconductor Logistics Decarbonization is a set of optimisation models and reproducible studies for inventory and transport planning in semiconductor logistics. Spare parts and finished goods move on air, ocean and road lanes with weekly capacity limits, committed delivery dates and a carbon budget. The studies ask which information is worth acquiring, how forecast error changes inventory and transport decisions, and whether the cost of information processing and optimisation is worth paying. All operational data are synthetic; ASML and Marvell serve only as motivating cases.

## Methods

| Component | Approach |
|---|---|
| Network planning | Multi-SKU, multi-modal mixed-integer programme with fixed charges, disruption-dependent lead times and capacities, air reservations, service floors and carbon caps or prices; a two-stage stochastic version reports VSS, EVPI and dual-bound intervals |
| Rolling inventory | Weekly re-planning under unknown demand with scenario MPC, base-stock and forecast variants, and history-conditional scenario trees |
| Decision graph QA | Each rolling dispatch decision becomes 31 linked questions answered by an optimiser, used to measure the value of each kind of information |
| Notice-to-plan workflow | Carrier notice retrieval, parameter extraction, user confirmation, plan comparison and a decision memo, on the command line or in a browser |
| Query and extraction studies | Budgeted information queries with dynamic programming, behaviour cloning and PPO; extraction of facts from carrier notices |

Mixed-integer and linear programmes are solved with HiGHS. Network plans are re-costed by an independent accounting routine.

## Key results

| Question | Result | Source |
|---|---|---|
| What does a disruption cost? (12 SKUs, 16 weeks) | ASML-inspired Red Sea diversion: cost +12.38%, CO2e +28.39%. A 25% CO2e cut at 98% service costs +1.76% for ASML (average 187 USD/t) and +13.12% for Marvell (24,756 USD/t). VSS: 864 USD for ASML, about zero for Marvell | [Report](benchmark_results/network_planning/report.md) |
| Does a better forecast pay in rolling inventory? | Mean simulated cost (synthetic units): scenario MPC 282.24, base-stock 330.62, with higher emissions for MPC (109.69 against 95.00). Against the original EWMA forecast, a faster EWMA raises cost by 7.19% and a seasonal short window by 8.48%; a negative binomial demand model changes cost by +2.06% (interval spans zero) | [Baselines](docs/rolling_inventory_results.md), [forecasts](docs/rolling_forecast_results.md), [distribution](docs/rolling_distribution_results.md) |
| Does demand dependence improve rolling dispatch? (160 paths) | Decisions change on 133 of 160 paths, but cost is equivalent: difference +0.205 (+0.08%), 95% interval [−1.662, +2.071], inside the preregistered ±2% margin (±5.102) | [Summary](docs/rolling_tree_summary.md) |
| Which information changes a dispatch decision? (352 test graphs) | Planning each SKU on a fixed share of capacity and carbon costs most: +9.45 synthetic units [4.19, 15.65], fill rate 2.29 points lower. Ignoring goods in transit raises emissions by 1.33 [0.68, 2.05]. Replacing the rolling forecast with the long-run mean raises the planned excess (+6.90) but not the realised cost (−3.05 [−7.75, 0.39]) | [Evaluation](docs/decision_graph_qa_eval.md) |
| Is a language model worth its cost on these questions? | A general-purpose language model (gpt-6.2-sol) chose an optimal dispatch in all 96 calls (32 pilot graphs × 3 contexts), at 0.04–0.06 USD and about 1–1.5 minutes per decision; the optimiser takes 0.016 s | [Evaluation](docs/decision_graph_qa_llm.md) |
| Does a learned query policy beat search? (1,000 contexts, 5 seeds) | Mean regret: behaviour cloning 3.12%, PPO 3.15% (difference interval spans zero), two-step search 0.63%, iterative dynamic programming 0.05% | [Results](docs/query_final_results.md) |

All results come from synthetic instances and have not been independently verified. The query-policy and rolling-inventory studies are re-executed in CI; the other results were executed once. Negative results and failed checks are kept in the linked documents.

## Installation

Python 3.12 on Windows or Linux is required. HiGHS comes with SciPy and the `highspy` package in the lock file; no other solver is needed.

```bash
git clone https://github.com/nomoretry/semiconductor-logistics-decarbonization.git
cd semiconductor-logistics-decarbonization
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install --require-hashes -r requirements/planning.txt
python -m pip install --no-deps --no-build-isolation -e .
```

On Windows, run `$env:PYTHONUTF8 = "1"` in PowerShell before the commands below.

## Quick start

```bash
python -m planning_agent flow
```

The workflow runs offline with the rule parser. It reads a sample carrier notice, shows the parsed disruption with the source text behind each parameter, waits for confirmation, solves both plans and writes a memo. With the default assumptions the disrupted plan costs 60,711 USD against 55,253 USD (+9.88%) and emits 27.12 t against 20.82 t CO2e (+30.26%), with 100% service in both.

```bash
python -m planning_agent flow --mode notice      # retrieve and cite real carrier notices
python -m streamlit run planning_agent/app.py    # the same steps in a browser
```

## Reproducing results

```bash
make planning-test     # planning and workflow tests
make quality           # Ruff and strict mypy
make lock-check        # lock files match pyproject.toml and constraints.txt
make verify-final      # re-execute the frozen query-policy study
python -m rolling_tree verify5
python -m decision_graph_qa verify --data benchmark_results/decision_graph_qa_v1
python -m decision_graph_qa verify-eval --out benchmark_results/decision_graph_qa_eval_v1
```

The last three commands recompute the scenario-tree closing test from saved ledgers, check the hashes and schema of the 880 decision graphs, and recompute the offline information-value evaluation, all without solving. None of these commands calls a model API; `make lock-check` reads package metadata from PyPI and needs a POSIX shell. Without Make, run the commands listed under each target in the [Makefile](Makefile); other commands are in the [command reference](docs/commands.md).

## Repository structure

| Path | Contents |
|---|---|
| `network_planning/`, `asml/`, `marvell/` | Planning engine and the two case definitions |
| `rolling_inventory/`, `rolling_forecast/`, `rolling_distribution/`, `rolling_recourse/`, `rolling_sensitivity/`, `rolling_tree/` | Rolling inventory studies |
| `decision_graph_qa/` | Decision graph dataset, offline evaluation and model evaluation |
| `planning_agent/` | Notice-to-plan workflow, retrieval, browser app and evaluations |
| `notice_benchmark/`, `notice_facts/`, `real_notice_eval/`, `llm/`, `query_*/` | Notice extraction and query-policy studies |
| `decision_benchmark/`, `coupled_decision/`, `budgeted_decision/` | Earlier information-cost and shared-capacity audits |
| `semiconductor_logistics/`, `shared/` | Command-line entry point for the studies and shared optimisation helpers |
| `benchmarks/`, `benchmark_results/` | Frozen protocols, inputs and archived evidence with SHA256 manifests |
| `data_sources/` | Public source registry, emission factors, data audits and the carrier notice corpus |
| `reports/`, `reviews/` | Generated study reports and review records |
| `docs/` | User guide, methods, protocols and result documents |
| `requirements/`, `scripts/`, `tests/` | Hash-locked dependency files, command-line tools and the test suite |

## Documentation

- [User guide](docs/user_guide.md): installation, modes, command line and browser steps, troubleshooting
- [Technical overview](docs/technical_overview.md): formulation, modules and interfaces
- [Research design](docs/research_design.md): questions, acceptance criteria and evidence levels
- [Command reference](docs/commands.md)
- [All documents](docs/README.md), grouped by purpose

## Limitations

- Orders, prices, capacities and disruption sizes are synthetic assumptions; distances and emission factors come from public sources. Results compare policies under these assumptions and do not measure company operations.
- The research lines are evaluated separately; no end-to-end validation links them.
- Evaluation tasks for the notice-to-plan workflow were written by one author, and references for real notices are provisional and not reviewed by a person.
- CI runs on Ubuntu with Python 3.12. On Windows the full suite has 17 known failures in frozen modules; macOS is not tested.
- The largest planning instance has 26,065 variables, 32 of them binary; there is no decomposition method and no commercial solver comparison.

## Citation and license

Cite with [CITATION.cff](CITATION.cff). Code and documentation are released under the [MIT License](LICENSE). Third-party datasets, carrier notice excerpts, stored outputs of external language models and one reference helper keep their own terms, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md); provenance is recorded in [docs/source_history.md](docs/source_history.md).
