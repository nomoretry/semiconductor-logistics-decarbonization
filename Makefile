PYTHON ?= python
CLI = $(PYTHON) -m semiconductor_logistics

.PHONY: sync lock lock-check test smoke benchmark verify report ci ci-core ci-foundation verify-core verify-final verify-components verify-rolling verify-sensitivity verify-strict-training package-check download-data real-notices decision-audit planning-sync planning-test planning-report planning-eval planning-ci lint typecheck quality

# Installs come from hash-locked files. uv resolves them for every platform (Python 3.12) from pyproject.toml
# and the tested versions in constraints.txt, using only releases published before LOCK_DATE, so the same
# command gives the same files; `make lock-check` fails when they are out of date.
LOCK_DATE = 2026-11-02T00:00:00Z
UV_COMPILE = $(PYTHON) -m uv pip compile pyproject.toml -c constraints.txt --universal --python-version 3.12 \
	--generate-hashes --exclude-newer $(LOCK_DATE) --no-header --quiet
DEV_EXTRAS = --extra dev
PLANNING_EXTRAS = --extra dev --extra planning --extra agent --extra ui
# What a public deployment of planning_agent/app.py installs; hosts look next to the entry point first.
WEB_EXTRAS = --extra planning --extra ui

sync:
	$(PYTHON) -m pip install --require-hashes -r requirements/dev.txt
	$(PYTHON) -m pip install --no-deps --no-build-isolation -e .

lock:
	$(UV_COMPILE) $(DEV_EXTRAS) -o requirements/dev.txt
	$(UV_COMPILE) $(PLANNING_EXTRAS) -o requirements/planning.txt
	$(UV_COMPILE) $(WEB_EXTRAS) -o planning_agent/requirements.txt

lock-check:
	tmp=$$(mktemp -d) && $(UV_COMPILE) $(DEV_EXTRAS) -o $$tmp/dev.txt && \
	$(UV_COMPILE) $(PLANNING_EXTRAS) -o $$tmp/planning.txt && \
	$(UV_COMPILE) $(WEB_EXTRAS) -o $$tmp/web.txt && \
	diff -u requirements/dev.txt $$tmp/dev.txt && diff -u requirements/planning.txt $$tmp/planning.txt && \
	diff -u planning_agent/requirements.txt $$tmp/web.txt

# Ruff and strict mypy on the maintained planning modules; hash-bound study packages keep their archived bytes.
LINT_PATHS = network_planning planning_agent electric_freight tests/test_electric_freight.py tests/test_network_planning.py tests/test_planning_agent.py tests/test_planning_graph.py tests/test_decision_workflow.py tests/test_notice_retrieval.py tests/test_llm_safety.py tests/test_planning_eval_v2.py tests/test_scenario_scope.py tests/test_eval_followup.py tests/test_scope_misread.py scripts/run_scope_misread.py scripts/run_scope_value.py scripts/run_scope_seeds.py scripts/run_electric_freight.py scripts/run_electric_freight_refinement.py tests/test_fleet.py scripts/run_fleet.py scripts/summarize_fleet.py scripts/check_fleet_presolve.py multi_echelon_rl tests/test_multi_echelon_rl.py tests/test_multi_echelon_evaluation.py tests/test_multi_echelon_marl_v2.py

lint:
	$(PYTHON) -m ruff check $(LINT_PATHS)

typecheck:
	$(PYTHON) -m mypy

quality: lint typecheck

test:
	$(PYTHON) -m unittest discover -s tests -v

# Small numerical/tool replay plus an API estimate; no credentials or downloads.
# Results have their own directory so archived benchmark evidence stays intact.
smoke:
	$(CLI) evaluate --output artifacts/smoke/notices
	$(CLI) verify-run --output artifacts/smoke/notices
	$(CLI) workflow-audit --tasks 3 --output artifacts/smoke/workflow
	$(CLI) workflow-audit --verify --output artifacts/smoke/workflow
	$(CLI) api --split development --max-calls 3 --output artifacts/smoke/api
	$(CLI) decision-audit --tasks 3 --output artifacts/smoke/decision
	$(CLI) decision-audit --verify --output artifacts/smoke/decision
	$(CLI) real-notices offline --dataset benchmarks/real_notices_v1/dataset.json --output artifacts/smoke/real_notices
	$(CLI) coupled-audit --contexts 3 --output artifacts/smoke/coupled
	$(CLI) coupled-audit --verify --output artifacts/smoke/coupled
	$(CLI) notice-facts validate
	$(CLI) notice-facts offline --output artifacts/smoke/notice_facts
	$(CLI) notice-facts api --output artifacts/smoke/notice_facts
	$(CLI) scale-audit --smoke --output artifacts/smoke/decision_scale
	$(PYTHON) -m scripts.smoke_query_budget
	$(CLI) query-bc --smoke-check
	$(CLI) query-ppo --smoke-check
	$(CLI) query-study smoke-check
	$(CLI) query-components smoke-check
	$(CLI) rolling-inventory smoke-check
	$(CLI) rolling-sensitivity smoke-check
	$(CLI) rolling-forecast smoke-check
	$(CLI) rolling-distribution smoke-check

# Full grid includes the external demand analogue; download-data is explicit.
benchmark:
	$(CLI) optimize --project both

verify-core:
	$(CLI) verify-run
	$(CLI) workflow-audit --verify
	$(CLI) score-api --run benchmark_results/api_smoke
	$(CLI) compare-api --run benchmark_results/api_test --repeat-run benchmark_results/api_repeat --output artifacts/comparison_replay
	$(CLI) decision-audit --verify --output benchmark_results/decision_development
	$(PYTHON) -m scripts.verify_real_notice_archive
	$(PYTHON) -m scripts.verify_notice_facts_archive
	$(CLI) coupled-audit --verify --output benchmark_results/coupled_development
	$(CLI) scale-audit --verify --output benchmark_results/decision_scale
	$(CLI) query-budget --verify --output benchmark_results/query_budget_development
	$(PYTHON) -m scripts.diagnose_query_budget --verify
	$(CLI) query-bc --verify --output benchmark_results/query_bc_development
	$(PYTHON) -m scripts.diagnose_query_policy --verify
	$(PYTHON) -m scripts.verify_training_portable

verify-final:
	$(CLI) query-study verify-final

verify: verify-core verify-final

# Byte-identical checkpoint hashes require the original numerical dispatch.
# The default verifier binds those hashes to stored full coefficient arrays.
verify-strict-training:
	$(CLI) query-ppo --verify --output benchmark_results/query_ppo_development
	$(CLI) query-study verify-development

report:
	$(CLI) report

package-check:
	$(PYTHON) scripts/check_package.py

download-data:
	$(CLI) download-data

real-notices:
	$(CLI) real-notices offline --dataset benchmarks/real_notices_v1/dataset.json --output artifacts/real_notices

decision-audit:
	$(CLI) decision-audit --tasks 200 --output artifacts/decision_audit

verify-components:
	$(CLI) query-components verify

ci-core: test smoke verify package-check

verify-rolling:
	$(CLI) rolling-inventory verify

ci-foundation: test smoke verify-core verify-recourse package-check

verify-sensitivity:
	$(CLI) rolling-sensitivity verify

verify-forecast:
	$(CLI) rolling-forecast verify

verify-distribution:
	$(CLI) rolling-distribution verify

.PHONY: verify-recourse
verify-recourse:
	$(CLI) rolling-recourse verify

ci: ci-core verify-components verify-rolling verify-sensitivity verify-forecast verify-distribution verify-recourse

# Optional OR planning engine and planning agent (PuLP + HiGHS); runs offline without an LLM key.
planning-sync:
	$(PYTHON) -m pip install --require-hashes -r requirements/planning.txt
	$(PYTHON) -m pip install --no-deps --no-build-isolation -e .

planning-test:
	$(PYTHON) -m unittest tests.test_network_planning tests.test_planning_agent tests.test_planning_graph tests.test_decision_workflow tests.test_notice_retrieval tests.test_llm_safety tests.test_planning_eval_v2 tests.test_scenario_scope tests.test_eval_followup tests.test_scope_misread tests.test_electric_freight tests.test_fleet -v

planning-report:
	$(PYTHON) -m network_planning report --output benchmark_results/network_planning

planning-eval:
	$(PYTHON) -m planning_agent --agent rule eval --output benchmark_results/planning_agent

planning-ci: planning-test
	$(PYTHON) -m network_planning report --quick --output artifacts/planning/report
	$(PYTHON) -m planning_agent --agent rule demo --output artifacts/planning/demo
	$(PYTHON) -m planning_agent --agent rule eval --split dev --output artifacts/planning/eval
	$(PYTHON) -m planning_agent replay --output artifacts/planning/replay
	$(PYTHON) -m planning_agent flow --yes --output artifacts/planning/flow
	$(PYTHON) -m planning_agent corpus build --check
	$(PYTHON) -m planning_agent corpus evaluate --check
	$(PYTHON) -m planning_agent flow --mode notice --yes --output artifacts/planning/flow-notice
