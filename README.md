# idea-to-spec-ai — framework

> Multi-agent SDD framework: raw business request → verifiable
> specification. Prompts, methods, skills, templates, and machine gates that
> turn an "idea" into a traceable set of artifacts and show where a human
> must step in.

## What's inside

| Layer | Folder | What it is |
|---|---|---|
| Prompts | `prompts/` | roles, rules, start prompt, measurement ledger |
| Methods | `methods/` | fact/hypothesis/forecast, variants, strategy, decision-keeper |
| Skills | `skills/` | `<name>/SKILL.md` catalogs + `registry.yaml` |
| Subagents | `subagents/` | fact-check and requirements-critic before the Spec-gate |
| Templates | `templates/` | artifacts, Mermaid, BPMN, regional checklists |
| Eval | `eval/` | promptfoo cases, mock replay, real run on Ollama |
| Gates | `scripts/` | scaffold, render, `check_*`, eval wiring |
| Contracts | `tests/` | pytest checks for prompts, schemas, and runs |
| Examples | `output/` | ten reference runs (`auto-001`…`auto-007`, `chat-001`, `chat-002`, `sdd-001`) |

The source of truth for roles and artifacts is `handout-index.md`. Pipeline
architecture is `architecture.md`. Regional standards are `standards-mapping.md`.

## Requirements

| Tool | Version | Why |
|---|---|---|
| `node` | 18+ | mermaid-cli and promptfoo |
| `mmdc` | **>= 12.0.0** | native use case diagrams (`usecase-beta`) |
| `make` | **GNU make** | commands (on macOS — `brew install make`, then `gmake`) |
| `bash` | 3.2+ | gate scripts |
| Python | 3.11+ | `check_run`, eval wiring; run via `uv run python` |
| `uv` | >= 0.5 | gate and eval environment; the only runtime dependency is `pyyaml` |
| `npm` | 18+ | promptfoo (`make eval-setup`) |
| `git` | any | `check-runs` — the list of runs |
| Ollama + `qwen3:8b` | — | real run via `make eval` |

Check: `make setup` (on macOS — `gmake setup`).

## Platforms

| Platform | Status | How to run |
|---|---|---|
| Linux | full support | `make <target>` |
| macOS | supported, GNU make required | `brew install make`, then `gmake <target>` |
| Windows | WSL2 (recommended) or Git for Windows | `PYTHON=python`, POSIX shell |

Native cmd/PowerShell is not supported: the `Makefile` requires `/bin/bash`.
Details and workarounds — `docs/platforms.md`.

## Quick start

1. `make setup` — check the environment.
2. Open `prompts/start.md`, paste the raw idea, and pick a mode
   (`auto` / `chat` / `hybrid`).
3. `make scaffold RUN=demo-001` — lay out the run skeleton in `output/demo-001/`.
   The runs directory is set by `OUT_ROOT` (default `output`); it is also
   used by `render`, `check-run`, `check-runs`, `analytics`, and
   `clean-run`. An absolute path is handy when the framework lives in a
   subfolder of a project and the artifacts should stay in the project:
   `make scaffold RUN=demo-001 OUT_ROOT=/path/to/project/specs`.
4. Fill in the artifacts by role and pass the gates BA → SA → fact-check →
   requirements-critic → Spec-gate.
5. `make check-run RUN=demo-001` — verify the run's consistency.

## Connecting

The framework is connected by path: root + the `prompts/start.md` entry point.
Skills are not copied; the agent reads them by relative paths.

```bash
uv run idea-to-spec-framework connect --framework .
```

Three modes (local path, dependency, agent in a project), the contract, and
verification — `docs/connect.md`.

## Using as a dependency

The package ships the framework content and unpacks it into the consumer's
directory (e.g. workshop materials):

```bash
uv add "idea-to-spec-framework @ git+https://github.com/maxbogus/idea-to-spec-framework.git@v0.4.1"
uv run idea-to-spec-framework export --dest framework   # unpack
uv run idea-to-spec-framework verify --dest framework   # check against the manifest
```

`export` copies `prompts/`, `methods/`, `skills/`, `subagents/`,
`templates/`, `eval/`, `output/`, `docs/`, `scripts/`, `tests/`, the root
documents, `LICENSE`, and the lock files (`uv.lock`, `package-lock.json`), so
that the install is reproducible for the consumer. `.github/` is not copied. In
the target directory a `.export-manifest.json` remains (version and sha256 of
each file) — `verify` uses it to detect manual edits and deletions. Re-exporting
over an existing one requires `--force` and never deletes a directory that was
not created by export.

Content ends up in the package at build time (`force-include` in `pyproject.toml`),
so there are no second copies in the repository.

The wheel contains the same content that `export` unpacks (`_itsf/`) —
including `output/` with the reference runs: ~7 MB against the PyPI limit of
100 MB per file. `plan/` and `.github/` do not go into the sdist: they are
internal workings, and export does not copy them either.

The only runtime dependency is `pyyaml`: contracts, schemas, and checklists
are described in YAML, and `import yaml` lives in the run-assembly core, not
just in the checks.

## Export to TaskHub

A run is laid out into the TaskHub contract (`docs/backlog`): one markdown file
per node, YAML frontmatter with `id/title/type/parent/...`. Requirements
(`BR/FR/NFR/UC`) become nodes of `type: requirement`, plan tasks become
`type: task`, WBS becomes `type: epic`.

```bash
# requirements always; T-* and WBS — if plan.json exists in the run directory
uv run idea-to-spec-framework export-taskhub --run output/auto-001 \
  --dest ../my-project/docs/backlog/itsf-auto-001 --run-id auto-001

make taskhub-export RUN=auto-001 DEST=<project>/docs/backlog/itsf-auto-001
```

The receiving side's contract is `taskhub.services.backlog_importer`: the import
is idempotent, `depends_on` builds `blocked_by`, `relates_to` — `relates`,
`parent` — the hierarchy. Export is deterministic, so a repeated run does not
create duplicates.

### TaskHub export conventions

- **priority**: TaskHub uses an integer `1..5` (`1` = high/now, `5` = low/deferred);
  the exporter parses `P0..P4` from artifact text into `meta.priority`.
- **meta.rice**: object of positive `R`, `I`, `C` (`score = R·I·C / E`). `E`
  (effort) is optional and, in this project, is in **hours** — the same unit as
  `estimate_hours` (e.g. `E: 4` ↔ 4 h). Do not mix units: effort written in
  person-days makes `score` incomparable.
- **estimate_hours**: a positive number of hours.
- **BACKLOG mirror**: statuses are canonical in TaskHub. Markdown backlog files
  (`docs/backlog`, a `BACKLOG.md` mirror) are a projection, not the source of
  truth — change state through TaskHub, not by editing the markdown by hand.
  Pass `--backlog-mirror` (or `MIRROR=1` to `make taskhub-export`) to also write
  a `BACKLOG.md` summary mirror into the export directory.

`plan.json` is the Project Manager role's response, saved to the run directory:
the field reference is `templates/plan.json`, the top level is `prompts/schemas.yaml`.
If `traceability-matrix.md` has a task column (`T-*`), `make check-run`
requires the plan: the matrix's tasks must be in the plan, and `requirement_refs`
must reference existing requirements. Without a plan only requirements are
exported, and the report warns about it.

A coverage status of `implemented` or `verified` requires a filled-in
"Commit / test" column: an empty cell or a dash with such a status is a
`make check-run` problem (P7). For `draft` and `approved` there is no evidence
yet, and that is fine — the plan is not obliged to reference a commit that
does not exist.

The reference itself is checked by a separate gate that needs the project's
repository: `make check-links RUN=demo-001 REPO=<project>` resolves the sha via
`git cat-file` and the paths via the filesystem. For CI without a full clone,
`make check-links RUN=demo-001 GIT=<remote>` (or `--git`) resolves commits via
`git ls-remote` / a point `git fetch --depth=1` and paths via the HEAD tree
(`git ls-tree`). The gate is report-only locally (`STRICT=1` — exit code 1),
becomes strict by default when the `CI` environment variable is set, and
prints `skipped` without `REPO`/`GIT`: a spec may be exported without a
repository, and a shallow clone does not know old commits.

A run change is declared by export: `--supersedes <old-run>` writes
`meta.supersedes` into every node, and the TaskHub importer archives the old run
entirely — requirements and tasks (nodes stay in history but leave the work
queue). Without the declaration, export warns that the directory already contains
another run: otherwise the backlog grows by a set of requirements per run.

## Commands

```bash
make setup                 # preflight: node, mmdc >= 12, make, mermaid-config
make scaffold RUN=demo-001 # run skeleton (base diagram set)
make scaffold-full RUN=demo-001
make render RUN=demo-001   # .mmd -> .png
make render-all
make check                 # full framework gate
make check-public          # publishability: paths, secrets, external dependencies
make skills-index          # regenerate skills/INDEX.md
make check-run RUN=demo-001
make check-runs            # all git-tracked runs
make check-dor RUN=demo-001 # diagram set completeness (STRICT=1 — fail)
make check-dor-runs        # same over every run (STRICT: a defect fails make check)
make check-links RUN=demo-001 REPO=<project>  # "Commit / test" links → git and files
make check-schemas         # role response schemas: prompts/schemas.yaml ↔ prompts ↔ eval
make check-artifact-contract # artifact contract: template columns ↔ role responses
make analytics RUN=demo-001
make pdf RUN=demo-001      # all .md and .png of a run into one PDF (pandoc + headless Chrome)
make list-runs
make start                 # show prompts/start.md
make eval-setup            # uv sync + npm install
make test-eval             # pytest contracts without a model
make e2e                   # end-to-end run: role responses → artifacts → gates → export
make e2e-taskhub           # round-trip with TaskHub (needs a neighboring taskhub checkout)
make eval-mock             # deterministic replay without an LLM
make eval                  # real run on qwen3:8b
make eval JSON_MODE=1      # A/B: Ollama format: "json" (off by default)
make eval-target FILTER="mode=chat"
make eval-compare MODELS="qwen3:8b qwen2.5:7b"
make taskhub-export RUN=auto-001 DEST=<project>/docs/backlog/itsf-auto-001
make lint-py               # ruff + mypy
make metrics-readme        # refresh README "Eval metrics" from latest eval report
make check-metrics-readme  # README metrics block is fresh
make metrics-log           # log eval metrics to MLflow (soft-degradation)
make metrics-selftest      # MLflow tracker self-test
```

## Prompt eval

- Cases — `eval/cases/roles.jsonl`: the contract (fields, `must_contain` /
  `must_not_contain`, mode discipline).
- `make eval-mock` — deterministic replay, green without an LLM. The config
  is generated into a temporary `.eval-config-mock.yaml`: the interpreter and the
  framework root are substituted as absolute paths (Windows, running from a foreign cwd).
- `make eval` — real run; the report goes to `docs/evaluation/`.
- Model failures are recorded as `xfail(strict=True)`, not masked.
- Analysis of findings — `docs/evaluation/README.md`, `prompts/ledger/`.

## Eval metrics (accuracy and prompt hits)

Refreshed before every push by `make metrics-readme` from the latest eval report
(`docs/evaluation/eval-<tag>.json`, via `scripts/summarize_eval.py`). Metrics are
reused from the mock: contract-hit precision/recall/F1, PR-AUC, drift (PSI) and
prompt-version regression, A/B power planning (MDE/CUPED).

`make check-metrics-readme` fails when the block is stale. `make metrics-log`
sends the same report to MLflow (soft-degradation: prints the metrics JSON and
does not fail without the package); `make metrics-airflow-up` /
`metrics-airflow-trigger` / `metrics-airflow-down` run the metrics DAG from
`infra/airflow/`.

<!-- METRICS:START -->
> Refreshed by `make metrics-readme` from the latest eval report.
> Numbers are measured, not placeholders.

| Metric | Value |
|---|---|
| Cases | 44 |
| Passed / failed | 42 / 2 |
| Hit rate (pass_rate) | 95.5% |
| Contract precision | 100.0% |
| Recall | 98.3% |
| F1 | 99.1% |
| PR-AUC (proxy) | 0.5189 |
| Fact discipline | 7/8 (87.5%) |
| Role-boundary violations | 0 |
| Mode violations | 0 |
<!-- METRICS:END -->

## End-to-end run (e2e)

- `make e2e` — role responses (mock provider) → run artifacts → gates →
  export to the backlog. No model and no network, green in CI.
- The artifact writer is `scripts/idea_to_spec/artifact_writer.py`; the contract
  "which role response lands in which file" is `prompts/artifact-contract.yaml`,
  checked against templates and role responses by the `make check-artifact-contract` gate.
- The traceability matrix is derived: the writer assembles it from requirements and
  the plan, and no role writes it.
- `make e2e-taskhub` — round-trip with TaskHub on an isolated DB. The test
  is skipped if there is no neighboring `taskhub` checkout: the package is public and
  must not pull the tracker into dependencies.

## Diagram completeness (DoR)

- `make run RUN=<id> IDEA="..."` (the machine pipeline) derives diagrams from the
  run artifacts: `scripts/idea_to_spec/diagram_builder.py` builds `.mmd`/`.bpmn`
  from `use-cases.md` (use-case, sequence, bpmn-process, activity), `spec.md` §9
  (c4-context/container/component, dfd-context/level1), `spec.md` §6 (er),
  `cjm.md` (cjm) and `plan.json` (gantt, dependency-graph). Nodes come from IDs —
  a diagram that cannot be derived is not built.
- Diagrams without a source (`er`, `dfd-level2`, `dfd-level3`, `c4-deployment`,
  `gantt`, `dependency-graph`) are declared `not_applicable` with a reason in
  `run-report.md` §«Пакеты диаграмм»; the scaffold stub is removed.
- `make check-dor RUN=<id> [PROFILE=<p>] [STRICT=1]` — completeness report; a
  stub (a copy of `templates/<name>.mmd`) counts as missing. Profiles: `base`,
  `full`, `startup`, `enterprise`, `ai`, `china`. Profile `auto` order: an
  explicit declaration in `run-report.md` §DoR (`| Профиль | full |`); otherwise
  a full-tier marker (`dfd-*`, `c4-component`, `c4-deployment`, `bpmn-process`,
  `activity`, `gantt`) → `full`, packs only → `base+packs`, nothing → `base`.
- `make check-dor-runs` — the same check over every run (STRICT: a defect fails
  `make check`); a fresh scaffold is skipped.

## Invariants

- **A fact without a source is not a fact.** The unconfirmed is marked as a
  hypothesis or assumption.
- **The role's response format is set only by the role's prompt.** The shared context
  does not contain role field names.
- **Reference material is not sent along with the model request** (glossary, gate
  checklists, orchestrator guide).
- **A diagram is derived.** Nodes are built from artifact IDs; the machine run
  builds them from artifacts (`scripts/idea_to_spec/diagram_builder.py`), and
  `check-dor-runs` fails on a template stub.
- **A skill is a self-contained directory.** `skills/<name>/SKILL.md` with
  frontmatter and `references/`; there are no external playbooks or the
  agent's personal configuration.
- **Gates are not skipped:** BA-gate → SA-gate → fact-check → Spec-gate.
- **`output/` holds verifiable examples.** A fresh scaffold contains
  placeholder IDs and by definition does not pass `check_run`.

## Documentation

- `architecture.md` — orchestrator, roles, modes, artifacts, gates.
- `handout-index.md` — role → method → skill → artifact → gate.
- `standards-mapping.md` — SDLC/PDLC and US / EU / RU standards.
- `docs/HANDOFF.md` — development state and measured findings.
- `docs/prompt-anatomy.md` — why the prompt produces this result.
- `docs/skills-rationale.md` — the skill selection criterion and its boundaries.
- `docs/agent-in-sdd-mode.md` — how to keep the agent in SDD mode.
- `docs/connect.md` — connecting by path and entry point.
- `docs/platforms.md` — Linux / macOS / Windows: requirements and limitations.
- `docs/visual-artifacts.md` — diagram catalog, packs, DoR profiles, reference-only.
- `docs/openspec-comparison.md` — comparison with OpenSpec and how to combine them.
