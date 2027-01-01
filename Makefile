SHELL := /bin/bash
.DEFAULT_GOAL := help

RUN ?= auto-001
OUT_ROOT ?= output
PACKS ?=
PROFILE ?=
STRICT ?=
REPO ?=
GIT ?=
MMDC ?= mmdc
MMDC_MIN ?= 12.0.0
MERMAID_CFG ?= templates/mermaid-config.json
SLIDES_BG ?= white
CONFIRM ?=
SCRIPTS := $(CURDIR)/scripts
OLLAMA_URL ?= http://localhost:11434
OLLAMA_MODEL ?= qwen3:8b
# Двоеточие в имени модели недопустимо в путях: qwen3:8b -> qwen3-8b.
OLLAMA_TAG ?= $(subst :,-,$(OLLAMA_MODEL))
# llama.cpp (llama-server) — OpenAI-совместимый /v1, альтернатива Ollama (ADR 0003).
LLAMACPP_PORT ?= 8080
LLAMACPP_URL ?= http://localhost:$(LLAMACPP_PORT)
LLAMACPP_MODEL ?= qwen3:8b
LLAMACPP_TAG ?= $(subst :,-,$(LLAMACPP_MODEL))-llamacpp
LLAMACPP_CTX ?= 16384
LLAMACPP_BIN ?= llama-server
LLAMACPP_MODEL_PATH ?=
# Предел вывода llama.cpp. Лимит Ollama (3500, шаблон eval) обрезал финальный
# ход трёхходового диалога ORCH-11 (`finish_reason=length`, пустой content) —
# llama-server честно исполняет `max_tokens`. 8192 — с запасом, как у DeepSeek;
# переопределяется `LLAMACPP_MAX_TOKENS=...`.
LLAMACPP_MAX_TOKENS ?= 8192
# A/B структурного вывода Ollama (`format: "json"`). По умолчанию выключено:
# поле меняет и содержание ответа, и метрику, поэтому включается замером
# (`make eval JSON_MODE=1`), а не постоянно. Замер 2026-11-27 на SA:
# невалидного JSON 1/5 -> 0/6, счёт кейсов 3/4 -> 3/4 (D024).
JSON_MODE ?=
# Трассировка вызова: метаданные Ollama (prompt_eval_count, eval_count,
# done_reason) и сырые дампы «промпт + ответ». Без них вытеснение контекста и
# битый JSON не воспроизвести: замер волны C («46 КБ -> 4096») остался только в
# рукописном журнале. Пути локальные и в .gitignore; переопределяются env.
EVAL_TRACE ?= docs/evaluation/traces/$(OLLAMA_TAG).jsonl
EVAL_RAW ?= docs/evaluation/raw/$(OLLAMA_TAG)
# DeepSeek через PlusVibe (OpenAI-совместимый агрегатор). Ключ — из окружения
# (`export PLUSVIBE_API_KEY=sk-pv-...`), в репозиторий не попадает.
DEEPSEEK_MODEL ?= deepseek-v4-flash-0731:free
PLUSVIBE_BASE_URL ?= https://plusvibeapi.ru/v1
DEEPSEEK_TAG ?= $(subst :,-,$(DEEPSEEK_MODEL))
# Предел вывода для DeepSeek: роли отдают длинный JSON, 3500 (лимит Ollama)
# обрезал ответ. reasoning выключается в клиенте (reasoning_effort=none).
DEEPSEEK_MAX_TOKENS ?= 8192
# promptfoo ставится локально (`make eval-setup`). Родительский каталог не
# используется: фреймворк переносится в чужой проект как самостоятельный.
PROMPTFOO ?= $(CURDIR)/node_modules/.bin/promptfoo
# Чем запускаются скрипты гейтов. Через uv, а не `python3`: объявленные
# зависимости живут в окружении проекта, и `python3` их не видит (F063 — 15
# целей обходили uv, поэтому `dependencies` были мёртвой строкой).
# Переопределяемо: `make check PYTHON=python` или `PYTHON="uv run --no-dev python"`.
PYTHON ?= uv run python

.PHONY: help setup check-prereqs scaffold scaffold-full scaffold-all run render render-all check check-refs check-fences check-diagrams check-bpmn check-sync check-skills skills-index check-gates gates-index check-pipeline pipeline-index check-gate check-public check-ledger check-cross-refs check-schemas check-prompt-hash check-artifact-contract check-method-roles check-eval-report check-run ac-to-tests backfill-gates record-source check-sources check-sources-runs quality-gates review-sources sources-index bench-gate bench-gate-live check-runs check-policy check-dor check-dor-runs check-links list-runs analytics cost-per-run pdf clean-png clean-run start eval-setup check-promptfoo eval eval-target eval-compare eval-deepseek eval-mock test-eval e2e e2e-taskhub lint-py taskhub-export metrics-selftest metrics-airflow-up metrics-airflow-trigger metrics-airflow-down metrics-readme check-metrics-readme metrics-log serve-llamacpp eval-llamacpp parity

help: ## Показать список целей
	@echo "Использование: make <target> [RUN=<id>]"
	@echo ""
	@grep -E '^[a-zA-Z0-9_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-16s %s\n", $$1, $$2}'
	@echo ""
	@echo "Переменные: RUN=$(RUN) OUT_ROOT=$(OUT_ROOT)"

setup: check-prereqs ## Первичная настройка: проверить окружение (node, mmdc, make, uv, git, python)

check-prereqs: ## Проверить node, mmdc >= MMDC_MIN, make, uv, git, python
	@PYTHON="$(PYTHON)" MMDC_MIN="$(MMDC_MIN)" bash $(SCRIPTS)/check-prereqs.sh

scaffold: ## Развернуть каркас прогона: make scaffold RUN=auto-002 (FULL=1 — все диаграммы, PACKS=data,ai — паки)
	@bash $(SCRIPTS)/scaffold-run.sh "$(RUN)" "$(if $(FULL),full,base)" "$(PACKS)" "$(OUT_ROOT)"

scaffold-full: ## Развернуть каркас прогона со всеми диаграммами: make scaffold-full RUN=auto-002
	@bash $(SCRIPTS)/scaffold-run.sh "$(RUN)" full "" "$(OUT_ROOT)"

scaffold-all: ## Каркас + расширенные диаграммы + все паки: make scaffold-all RUN=demo-all
	@bash $(SCRIPTS)/scaffold-run.sh "$(RUN)" all "" "$(OUT_ROOT)"

run: ## Полный прогон конвейера с реальной моделью (ночной, ~40 мин): make run RUN=auto-006 IDEA="..."
	@uv run python scripts/run_pipeline.py --run "$(RUN)" --idea "$(IDEA)" --out-root "$(OUT_ROOT)" --model "$(OLLAMA_MODEL)"

taskhub-export: ## Экспорт прогона в бэклог TaskHub: make taskhub-export RUN=auto-001 [DEST=<project>/docs/backlog/itsf-<run>] [SUPERSEDES=<old-run>] [FORMAT=md|json|ai-tasks] [MIRROR=1]
	@uv run idea-to-spec-framework export-taskhub --run "$(OUT_ROOT)/$(RUN)" $(if $(DEST),--dest "$(DEST)",) $(if $(SUPERSEDES),--supersedes "$(SUPERSEDES)",) $(if $(FORMAT),--format "$(FORMAT)",) $(if $(MIRROR),--backlog-mirror,)

render: ## Отрендерить .mmd -> .png: make render RUN=auto-001
	@bash $(SCRIPTS)/render-diagrams.sh "$(OUT_ROOT)/$(RUN)/diagrams" "$(MERMAID_CFG)"

render-all: ## Отрендерить диаграммы всех прогонов
	@shopt -s nullglob; \
	found=0; \
	for d in $(OUT_ROOT)/*/diagrams; do \
	  if compgen -G "$$d/*.mmd" >/dev/null; then \
	    echo "== $$d"; \
	    bash $(SCRIPTS)/render-diagrams.sh "$$d" "$(MERMAID_CFG)"; \
	    found=1; \
	  fi; \
	done; \
	if [ $$found -eq 0 ]; then echo "Нет прогонов с диаграммами в $(OUT_ROOT)/"; fi

check: check-prereqs check-refs check-fences check-diagrams check-bpmn check-sync check-skills check-gates check-pipeline check-public check-ledger check-cross-refs check-schemas check-prompt-hash check-artifact-contract check-eval-report check-runs check-dor-runs check-sources-runs ## Полная проверка раздатки и диаграмм

check-refs: ## Проверить, что все ссылки на md/mmd резолвятся
	@ok=1; \
	for ref in $$(grep -rhoE '(prompts|methods|skills|subagents|templates)(/[a-zA-Z0-9_*.-]+)*/[a-zA-Z0-9_*.-]+\.(md|mmd|bpmn|json|jsonl)' . --include='*.md' --include='*.mmd' --exclude-dir=node_modules --exclude-dir=.venv --exclude-dir=.git | sort -u); do \
	  case "$$ref" in *'*'*) continue;; esac; \
	  if [ ! -f "$$ref" ]; then echo "MISSING: $$ref"; ok=0; fi; \
	done; \
	if [ $$ok -eq 1 ]; then echo "check-refs: OK"; else echo "check-refs: FAILED" >&2; exit 1; fi

check-fences: ## Проверить парность ``` во всех .md
	@ok=1; \
	for f in $$(find . -name '*.md' -not -path './.git/*' -not -path './node_modules/*' -not -path './.venv/*'); do \
	  n=$$(grep -c '^```' "$$f" || true); \
	  if [ $$((n % 2)) -ne 0 ]; then echo "ODD FENCE: $$f ($$n)"; ok=0; fi; \
	done; \
	if [ $$ok -eq 1 ]; then echo "check-fences: OK"; else echo "check-fences: FAILED" >&2; exit 1; fi

check-diagrams: ## Проверить синтаксис всех .mmd рендером в temp
	@command -v $(MMDC) >/dev/null 2>&1 || { echo "ERROR: $(MMDC) не найден (npm i -g @mermaid-js/mermaid-cli)" >&2; exit 1; }; \
	tmp=$$(mktemp -d); trap 'rm -rf "$$tmp"' EXIT; \
	ok=1; \
	for f in $$(find . -name '*.mmd' -not -path './.git/*' -not -path './node_modules/*' -not -path './.venv/*'); do \
	  name=$$(echo "$$f" | tr '/' '_'); \
	  if $(MMDC) -i "$$f" -o "$$tmp/$${name%.mmd}.png" -b white >/dev/null 2>&1; then \
	    echo "diagram OK: $$f"; \
	  else echo "diagram FAIL: $$f"; ok=0; fi; \
	done; \
	if [ $$ok -eq 1 ]; then echo "check-diagrams: OK"; else echo "check-diagrams: FAILED" >&2; exit 1; fi

check-bpmn: ## Проверить, что .bpmn — well-formed XML
	@ok=1; \
	found=0; \
	for f in $$(find . -name '*.bpmn' -not -path './.git/*' -not -path './node_modules/*' -not -path './.venv/*'); do \
	  found=1; \
	  if $(PYTHON) -c "import sys, xml.etree.ElementTree as ET; ET.parse(sys.argv[1])" "$$f" 2>/dev/null; then \
	    echo "bpmn OK: $$f"; \
	  else echo "bpmn FAIL: $$f"; ok=0; fi; \
	done; \
	if [ $$found -eq 0 ]; then echo "check-bpmn: нет .bpmn"; exit 0; fi; \
	if [ $$ok -eq 1 ]; then echo "check-bpmn: OK"; else echo "check-bpmn: FAILED" >&2; exit 1; fi

check-sync: ## Проверить, что скилы/шаблоны/скрипты используются и режимы описаны
	@bash $(SCRIPTS)/check-sync.sh

check-cross-refs: ## Проверить согласованность идентификаторов в схемах ролей
	@uv run python scripts/check_cross_refs.py

check-schemas: ## Проверить машинно-читаемые схемы ответов ролей (prompts/schemas.yaml)
	@uv run python scripts/check_role_schemas.py

check-prompt-hash: ## Проверить реестр хешей промптов ролей (prompts/prompt-hashes.json)
	@uv run python scripts/prompt_hash.py --check

check-method-roles: ## Правило «роль получает только свои методы» (handout-index ↔ промпты)
	@$(PYTHON) $(SCRIPTS)/check_method_roles.py

check-artifact-contract: ## Проверить контракт артефактов: колонки шаблонов ↔ ответы ролей
	@uv run python scripts/check_artifact_contract.py

check-ledger: ## Проверить формат ledger (prompts/ledger/*.jsonl)
	@uv run python scripts/check_ledger.py

check-skills: ## Проверить реестр скилов и актуальность skills/INDEX.md
	@uv run python scripts/check_skills_registry.py
	@uv run python scripts/render_skills_index.py --check

check-gates: ## Проверить, что prompts/gate-checklists.md соответствует YAML
	@uv run python scripts/render_gate_checklists.py --check

gates-index: ## Перегенерировать prompts/gate-checklists.md из YAML
	@uv run python scripts/render_gate_checklists.py --write

check-pipeline: ## Проверить, что Шаг 3 в prompts/start.md соответствует prompts/pipeline.yaml
	@uv run python scripts/render_pipeline.py --check

pipeline-index: ## Перегенерировать Шаг 3 prompts/start.md из prompts/pipeline.yaml
	@uv run python scripts/render_pipeline.py --write

check-gate: ## Проверить ответ гейта по чеклисту: make check-gate FILE=gate.json [GATE=BA-gate]
	@uv run python scripts/check_gate.py "$(FILE)" $(if $(GATE),--gate $(GATE),)

skills-index: ## Перегенерировать skills/INDEX.md из реестра и frontmatter
	@uv run python scripts/render_skills_index.py --write


check-public: ## Проверить публикуемость: нет личных путей, секретов и внешних зависимостей
	@$(PYTHON) $(SCRIPTS)/check_public.py --root $(CURDIR)

check-eval-report: ## Проверить, что отчёт прогона соответствует набору (human-review, не fail)
	@uv run python scripts/check_eval_report_fresh.py

check-run: ## Проверить согласованность прогона: make check-run RUN=auto-002
	@$(PYTHON) $(SCRIPTS)/check_run.py "$(OUT_ROOT)/$(RUN)"

ac-to-tests: ## Скелеты pytest из BDD-критериев и test_id в матрице: make ac-to-tests RUN=auto-007
	@$(PYTHON) $(SCRIPTS)/ac_to_tests.py "$(OUT_ROOT)/$(RUN)"

backfill-gates: ## Бэкфилл §«Гейты» в прогоны OUT_ROOT (E2E-GATES-0.8)
	@$(PYTHON) $(SCRIPTS)/backfill_gates.py "$(OUT_ROOT)"

record-source: ## Записать источник в манифест: make record-source RUN=auto-002 FILE=path|URL=url [KIND=..] [LICENSE=..] [STATUS=..] [ADDED_BY=..] [NOTE=..]
	@$(PYTHON) $(SCRIPTS)/record_source.py "$(OUT_ROOT)/$(RUN)" $(if $(FILE),--file "$(FILE)",) $(if $(URL),--url "$(URL)",) $(if $(KIND),--kind "$(KIND)",) $(if $(LICENSE),--license "$(LICENSE)",) $(if $(STATUS),--status "$(STATUS)",) $(if $(ADDED_BY),--added-by "$(ADDED_BY)",) $(if $(NOTE),--note "$(NOTE)",)

check-sources: ## Проверить источники прогона: make check-sources RUN=auto-006
	@$(PYTHON) $(SCRIPTS)/check_sources.py "$(OUT_ROOT)/$(RUN)"

review-sources: ## Пересмотр оснований по хешу: make review-sources RUN=auto-006
	@$(PYTHON) $(SCRIPTS)/check_sources.py "$(OUT_ROOT)/$(RUN)" --review

sources-index: ## Собрать sources/index.md из манифеста: make sources-index RUN=auto-006
	@$(PYTHON) $(SCRIPTS)/sources_index.py "$(OUT_ROOT)/$(RUN)"

check-sources-runs: ## Проверить источники всех прогонов (OUT_ROOT; нет sources/ — пропуск)
	@runs=$$($(PYTHON) $(SCRIPTS)/list_runs.py "$(OUT_ROOT)") || exit 1; \
	ok=1; \
	for r in $$runs; do \
		if $(PYTHON) $(SCRIPTS)/check_sources.py "$(OUT_ROOT)/$$r" >/dev/null 2>&1; then \
			echo "  check-sources: OK $$r"; \
		else \
			echo "  check-sources: FAIL $$r"; \
			$(PYTHON) $(SCRIPTS)/check_sources.py "$(OUT_ROOT)/$$r" 2>&1 | sed 's/^/    /'; \
			ok=0; \
		fi; \
	done; \
	if [ $$ok -eq 1 ]; then echo "check-sources: OK"; else echo "check-sources: FAILED" >&2; exit 1; fi

quality-gates: ## Quality gates прогона (mandatory na = fail): make quality-gates RUN=auto-001
	@$(PYTHON) $(SCRIPTS)/quality_gates.py "$(OUT_ROOT)/$(RUN)"

bench-gate: ## Стенд замеров гейта (слой C): детерминированный прогон A–E + сверка снимка
	@uv run python scripts/bench_gate.py --mock --check

bench-gate-live: ## Стенд замеров гейта на реальной модели Ollama -> docs/evaluation/bench-gate-<tag>.json
	@uv run python scripts/bench_gate.py --model $(OLLAMA_MODEL) --out docs/evaluation/bench-gate-$(OLLAMA_TAG).json

check-policy: ## Проверить артефакты на PII/секреты (human-review, не fail)
	@$(PYTHON) $(SCRIPTS)/check_artifact_policy.py "$(OUT_ROOT)/$(RUN)"

check-dor: ## Полнота набора диаграмм: make check-dor RUN=auto-004 [PROFILE=full] [STRICT=1]
	@$(PYTHON) $(SCRIPTS)/check_dor.py "$(OUT_ROOT)/$(RUN)" $(if $(PROFILE),--profile $(PROFILE),) $(if $(STRICT),--strict,)

# Ссылки «Коммит / тест» резолвятся в репозитории проекта: REPO=<path> (рабочее
# дерево) или GIT=<remote> (без полного клона). Без них гейт печатает skipped.
# Вне CI report-only; в CI (переменная CI) строгий режим включается сам.
check-links: ## Разрешить ссылки «Коммит / тест» в матрице: make check-links RUN=auto-004 REPO=<project>|GIT=<remote> [STRICT=1]
	@$(PYTHON) $(SCRIPTS)/check_links.py "$(OUT_ROOT)/$(RUN)" $(if $(REPO),--repo "$(REPO)",) $(if $(GIT),--git "$(GIT)",) $(if $(STRICT),--strict,)

check-dor-runs: ## Полнота диаграмм всех прогонов (STRICT: exit 1 при проблеме)
	@runs=$$($(PYTHON) $(SCRIPTS)/list_runs.py "$(OUT_ROOT)") || exit 1; \
	ok=1; \
	for r in $$runs; do \
		if $(PYTHON) $(SCRIPTS)/check_dor.py "$(OUT_ROOT)/$$r" --strict >/dev/null 2>&1; then \
			echo "  check-dor: OK $$r"; \
		else \
			echo "  check-dor: FAIL $$r"; \
			$(PYTHON) $(SCRIPTS)/check_dor.py "$(OUT_ROOT)/$$r" 2>&1 | sed 's/^/    /'; \
			ok=0; \
		fi; \
	done; \
	if [ $$ok -eq 1 ]; then echo "check-dor-runs: OK"; else echo "check-dor-runs: FAILED" >&2; exit 1; fi

# Какие прогоны проверять, решает scripts/list_runs.py: отслеживаемые git
# (свежий scaffold содержит placeholder-ID и по определению не проходит
# check_run), а если git не применим — каталоги с диска. Пустой результат —
# ошибка, а не тихий успех. check_artifact_policy.py гейт не роняет
# (находки -> human-review), поэтому его вывод не влияет на код возврата.
check-runs: ## Проверить согласованность всех прогонов (OUT_ROOT)
	@runs=$$($(PYTHON) $(SCRIPTS)/list_runs.py "$(OUT_ROOT)") || exit 1; \
	ok=1; \
	for r in $$runs; do \
		if $(PYTHON) $(SCRIPTS)/check_run.py "$(OUT_ROOT)/$$r" >/dev/null 2>&1; then \
			echo "run OK: $$r"; \
		else \
			echo "run FAIL: $$r"; \
			$(PYTHON) $(SCRIPTS)/check_run.py "$(OUT_ROOT)/$$r" 2>&1 | sed 's/^/    /'; \
			ok=0; \
		fi; \
		$(PYTHON) $(SCRIPTS)/check_artifact_policy.py "$(OUT_ROOT)/$$r" 2>&1 | sed 's/^/  /'; \
	done; \
	if [ $$ok -eq 1 ]; then echo "check-runs: OK"; else echo "check-runs: FAILED" >&2; exit 1; fi

list-runs: ## Список прогонов (OUT_ROOT)
	@$(PYTHON) $(SCRIPTS)/list_runs.py "$(OUT_ROOT)" 2>/dev/null || echo "нет прогонов"

analytics: ## Сводка метрик прогона: make analytics RUN=auto-002
	@$(PYTHON) $(SCRIPTS)/session_analytics.py "$(OUT_ROOT)/$(RUN)"

cost-per-run: ## Стоимость прогона по ролям из трейса: make cost-per-run [RUN_DIR=output/auto-007] [JSON=1]
	@$(PYTHON) $(SCRIPTS)/cost_per_run.py "$(EVAL_TRACE)" $(if $(RUN_DIR),--run-dir "$(RUN_DIR)",) $(if $(JSON),--json,)

pdf: ## Собрать .md и .png прогона в один PDF: make pdf RUN=auto-006 [OUT=path.pdf]
	@$(PYTHON) $(SCRIPTS)/export_pdf.py "$(OUT_ROOT)/$(RUN)" $(if $(OUT),--out "$(OUT)",)

clean-png: ## Удалить отрендеренные PNG (source остаются)
	@shopt -s nullglob; \
	n=0; \
	for f in $(OUT_ROOT)/*/diagrams/*.png; do rm -f "$$f"; n=$$((n + 1)); done; \
	echo "clean-png: удалено $$n PNG"

clean-run: ## Удалить прогон (нужно CONFIRM=yes): make clean-run RUN=auto-002 CONFIRM=yes
	@if [ "$(CONFIRM)" != "yes" ]; then \
	  echo "Отказ. Предпросмотр: make -n clean-run RUN=$(RUN)"; \
	  echo "Затем: make clean-run RUN=$(RUN) CONFIRM=yes"; \
	  exit 1; \
	fi; \
	if [ -z "$(RUN)" ] || [ "$(RUN)" = "*" ] || [ "$(RUN)" = "/" ]; then \
	  echo "ERROR: укажи конкретный RUN" >&2; exit 1; \
	fi; \
	if [ ! -d "$(OUT_ROOT)/$(RUN)" ]; then \
	  echo "ERROR: нет $(OUT_ROOT)/$(RUN)" >&2; exit 1; \
	fi; \
	rm -rf "$(OUT_ROOT)/$(RUN)"; \
	echo "clean-run: удалён $(OUT_ROOT)/$(RUN)"

start: ## Показать стартовый промпт prompts/start.md
	@cat prompts/start.md

## Eval

eval-setup: ## Установить зависимости eval (uv sync + npm install)
	@uv sync --all-groups
	@npm install --no-audit --no-fund
	@echo "eval-setup: OK"

check-promptfoo: ## Проверить, что promptfoo установлен (make eval-setup)
	@test -e "$(PROMPTFOO)" || { \
		echo "ERROR: promptfoo не найден: $(PROMPTFOO)" >&2; \
		echo "Выполните: make eval-setup" >&2; \
		exit 1; \
	}

test-eval: ## Прогнать pytest eval-контракты без реальной модели
	@uv run pytest tests -q -m 'not slow'

e2e: ## Сквозной прогон пайплайна: ответы ролей → артефакты → гейты → экспорт
	@uv run pytest tests/test_e2e_pipeline.py tests/test_e2e_taskhub.py -q

e2e-taskhub: ## Сквозной round-trip с TaskHub (нужен соседний checkout taskhub)
	@uv run pytest tests/test_e2e_taskhub.py -q

eval-mock: check-promptfoo ## Детерминированный replay eval-кейсов без LLM (зелёный в CI)
	@echo "==> pytest-контракты (mock)"
	@uv run pytest tests -q -m mock
	@echo "==> promptfoo replay (exec-провайдер, без сети)"
	@uv run python scripts/make_eval_config.py --template eval/promptfooconfig.mock.yaml \
		--out $(CURDIR)/.eval-config-mock.yaml
	@$(PROMPTFOO) eval -c .eval-config-mock.yaml --no-cache --no-progress-bar 2>&1 | tail -5
	@rm -f .eval-config-mock.yaml

# Целевой замер: гоняет только подмножество кейсов, заданное фильтром
# promptfoo. Правило владельца (2026-11-24): измеряем только то, что
# оптимизируем, а не весь набор. Фильтр — регулярное выражение по полю
# metadata кейса (например, "mode=chat" или "scenario=ORCH").
#
# Отчёт пишется в docs/evaluation/eval-<тег>.local.json — путь уже в
# .gitignore, поэтому частичный замер не перезаписывает базовый отчёт
# eval-<тег>.json и не попадает в git.
eval-target: check-promptfoo ## Целевой замер подмножества кейсов (make eval-target FILTER="mode=chat")
	@test -n "$(FILTER)" || { echo "[FAIL] задайте FILTER, например FILTER=\"mode=chat\""; exit 1; }
	@curl -sf $(OLLAMA_URL)/api/tags > /dev/null || { \
		echo "[FAIL] Ollama недоступен на $(OLLAMA_URL)"; exit 1; }
	@echo "==> promptfoo против $(OLLAMA_MODEL), фильтр: $(FILTER)"
	@uv run python scripts/make_eval_config.py --model $(OLLAMA_MODEL) \
		$(if $(JSON_MODE),--json-mode) \
		--out $(CURDIR)/.eval-config-$(OLLAMA_TAG).yaml
	@ITSF_TRACE="$(EVAL_TRACE)" ITSF_RAW_DIR="$(EVAL_RAW)" \
		$(PROMPTFOO) eval -c .eval-config-$(OLLAMA_TAG).yaml --no-cache --no-progress-bar \
		--filter-metadata "$(FILTER)" \
		-o docs/evaluation/eval-$(OLLAMA_TAG).local.json 2>&1 | tail -8 || true
	@uv run python scripts/summarize_eval.py docs/evaluation/eval-$(OLLAMA_TAG).local.json
	@echo "trace: $(EVAL_TRACE) | raw: $(EVAL_RAW)"
	@rm -f .eval-config-$(OLLAMA_TAG).yaml

eval: check-promptfoo ## Прогнать eval-кейсы на локальной модели Ollama (make eval OLLAMA_MODEL=qwen3:8b)
	@curl -sf $(OLLAMA_URL)/api/tags > /dev/null || { \
		echo "[FAIL] Ollama недоступен на $(OLLAMA_URL)"; exit 1; }
	@echo "==> promptfoo против $(OLLAMA_MODEL)"
	@mkdir -p docs/evaluation
	@uv run python scripts/make_eval_config.py --model $(OLLAMA_MODEL) \
		$(if $(JSON_MODE),--json-mode) \
		--out $(CURDIR)/.eval-config-$(OLLAMA_TAG).yaml
	@ITSF_TRACE="$(EVAL_TRACE)" ITSF_RAW_DIR="$(EVAL_RAW)" \
		$(PROMPTFOO) eval -c .eval-config-$(OLLAMA_TAG).yaml --no-cache --no-progress-bar \
		-o docs/evaluation/eval-$(OLLAMA_TAG).json 2>&1 | tail -8 || true
	@uv run python scripts/summarize_eval.py docs/evaluation/eval-$(OLLAMA_TAG).json
	@echo "trace: $(EVAL_TRACE) | raw: $(EVAL_RAW)"
	@rm -f .eval-config-$(OLLAMA_TAG).yaml

eval-deepseek: check-promptfoo ## Eval на DeepSeek через PlusVibe (нужен PLUSVIBE_API_KEY)
	@: "$${PLUSVIBE_API_KEY:?export PLUSVIBE_API_KEY=sk-pv-... (ключ PlusVibe)}"
	@echo "==> promptfoo против $(DEEPSEEK_MODEL) (PlusVibe, free-tier)"
	@mkdir -p docs/evaluation
	@uv run python scripts/make_eval_config.py --model $(DEEPSEEK_MODEL) \
		--num-predict $(DEEPSEEK_MAX_TOKENS) \
		$(if $(JSON_MODE),--json-mode) \
		--out $(CURDIR)/.eval-config-$(DEEPSEEK_TAG).yaml
	@ITSF_BACKEND=openai ITSF_OPENAI_BASE_URL="$(PLUSVIBE_BASE_URL)" \
		ITSF_OPENAI_API_KEY="$(PLUSVIBE_API_KEY)" \
		ITSF_TRACE="docs/evaluation/traces/$(DEEPSEEK_TAG).jsonl" \
		ITSF_RAW_DIR="docs/evaluation/raw/$(DEEPSEEK_TAG)" \
		$(PROMPTFOO) eval -c .eval-config-$(DEEPSEEK_TAG).yaml --no-cache --no-progress-bar --max-concurrency 1 \
		-o docs/evaluation/eval-$(DEEPSEEK_TAG).json 2>&1 | tail -8 || true
	@uv run python scripts/summarize_eval.py docs/evaluation/eval-$(DEEPSEEK_TAG).json
	@echo "trace: docs/evaluation/traces/$(DEEPSEEK_TAG).jsonl"
	@rm -f .eval-config-$(DEEPSEEK_TAG).yaml

eval-compare: ## Сравнить модели на eval-кейсах (make eval-compare MODELS="qwen3:8b qwen2.5:7b")
	@for m in $(MODELS); do \
		echo "=== $$m ==="; \
		$(MAKE) --no-print-directory eval OLLAMA_MODEL=$$m; \
	done

lang-pivot-spike: ## LANG-0.1: замер пивота входа RU→EN (make lang-pivot-spike STEP=prep|run|score)
	@$(PYTHON) $(SCRIPTS)/lang_pivot_spike.py $(or $(STEP),prep)

# --- llama.cpp (llama-server) как альтернатива Ollama (ATOM-4) ---
# llama-server говорит на OpenAI-совместимом /v1/chat/completions, поэтому
# отдельный транспорт не нужен: eval/прогон идут через `ITSF_BACKEND=openai`.
serve-llamacpp: ## Поднять llama-server (llama.cpp) на OpenAI-compat /v1 (LLAMACPP_MODEL_PATH=<gguf>)
	@command -v "$(LLAMACPP_BIN)" >/dev/null 2>&1 || { \
		echo "[FAIL] $(LLAMACPP_BIN) не найден — установите llama.cpp (задайте LLAMACPP_BIN=/path/to/llama-server)"; exit 1; }
	@test -n "$(LLAMACPP_MODEL_PATH)" || { \
		echo "[FAIL] задайте LLAMACPP_MODEL_PATH=/path/to/qwen3-8b-q4_k_m.gguf"; exit 1; }
	@echo "==> $(LLAMACPP_BIN) $(LLAMACPP_MODEL_PATH) на $(LLAMACPP_URL) (ctx $(LLAMACPP_CTX))"
	"$(LLAMACPP_BIN)" -m "$(LLAMACPP_MODEL_PATH)" --host 127.0.0.1 --port $(LLAMACPP_PORT) \
		--ctx-size $(LLAMACPP_CTX) -fa on

# Reasoning выключен: qwen3:8b на llama.cpp с reasoning «думает» в ORCH-11
# turn4 >8k токенов (content пуст) → 300с таймаут → retry-цикл. С
# ITSF_OPENAI_REASONING=none диалог завершается (ADR 0003, ATOM-4.6).
eval-llamacpp: check-promptfoo ## Eval на локальном llama.cpp (llama-server, OpenAI-compat /v1)
	@curl -sf $(LLAMACPP_URL)/v1/models > /dev/null || { \
		echo "[FAIL] llama-server недоступен на $(LLAMACPP_URL)/v1 (make serve-llamacpp)"; exit 1; }
	@echo "==> promptfoo против $(LLAMACPP_MODEL) (llama.cpp)"
	@mkdir -p docs/evaluation
	@uv run python scripts/make_eval_config.py --model $(LLAMACPP_MODEL) \
		--num-predict $(LLAMACPP_MAX_TOKENS) \
		$(if $(JSON_MODE),--json-mode) \
		--out $(CURDIR)/.eval-config-$(LLAMACPP_TAG).yaml
	@ITSF_BACKEND=openai ITSF_OPENAI_BASE_URL="$(LLAMACPP_URL)/v1" \
		ITSF_OPENAI_MODEL="$(LLAMACPP_MODEL)" ITSF_OPENAI_REASONING=none \
		ITSF_TRACE="docs/evaluation/traces/$(LLAMACPP_TAG).jsonl" \
		ITSF_RAW_DIR="docs/evaluation/raw/$(LLAMACPP_TAG)" \
		$(PROMPTFOO) eval -c .eval-config-$(LLAMACPP_TAG).yaml --no-cache --no-progress-bar --max-concurrency 1 \
		-o docs/evaluation/eval-$(LLAMACPP_TAG).json 2>&1 | tail -8 || true
	@uv run python scripts/summarize_eval.py docs/evaluation/eval-$(LLAMACPP_TAG).json
	@echo "trace: docs/evaluation/traces/$(LLAMACPP_TAG).jsonl"
	@rm -f .eval-config-$(LLAMACPP_TAG).yaml

parity: ## Parity-отчёт: посеянные дефекты ↔ eval-контракт критика (ATOM-3.1)
	@uv run python scripts/parity_report.py

lint-py: ## Линтинг Python eval-обвязки и пакета: ruff + mypy
	@uv run ruff check scripts tests idea_to_spec_framework.py itsf_taskhub.py
	@uv run mypy scripts tests idea_to_spec_framework.py itsf_taskhub.py

## Metrics (Airflow + MLflow)

metrics-selftest: ## Проверить MLflow-трекер (soft-degradation) без установленного mlflow
	@uv run python scripts/mlflow_tracker.py --selftest

metrics-airflow-up: ## Поднять стек Airflow+MLflow (METRICS-0.5)
	@docker compose -f infra/airflow/docker-compose.yml up airflow-init
	@docker compose -f infra/airflow/docker-compose.yml up -d postgres mlflow airflow-webserver airflow-scheduler

metrics-airflow-trigger: ## Ручной запуск metrics_dag в поднятом стеке
	@docker compose -f infra/airflow/docker-compose.yml exec airflow-scheduler airflow dags trigger metrics_dag

metrics-airflow-down: ## Остановить стек Airflow+MLflow
	@docker compose -f infra/airflow/docker-compose.yml down

metrics-readme: ## Обновить секцию «Метрики eval» в README из последнего eval-отчёта (METRICS-0.7)
	@uv run python scripts/render_metrics_readme.py

check-metrics-readme: ## Проверить, что секция «Метрики eval» в README актуальна
	@uv run python scripts/render_metrics_readme.py --check

metrics-log: ## Залогировать метрики eval-отчёта в MLflow (soft-degradation): make metrics-log [REPORT=...]
	@uv run python scripts/eval_to_mlflow.py "$(or $(REPORT),docs/evaluation/eval-$(OLLAMA_TAG).json)" --model "$(OLLAMA_MODEL)"
