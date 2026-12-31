---
id: PFA-0.5
title: "PFA-0.5. Обвязка: скил, гейт, handout-index, eval-кейс"
type: subtask
status: ready
priority: P1
effort: 2
unit: hours
depends_on: [PFA-0.4]
parent: PFA-0
tags: [sources, gate, skills, donor-LOC-PF-01]
rice: {R: 4, I: 1, C: 0.9, score: 1.8}
meta:
  donor: LOC-PF-01
  plan: plan/pf-adoption/README.md
  epic: PFA-0
acceptance_criteria:
  - "skills/collect-sources: обновлён SKILL, добавлен references/sources-contract.md, запись в registry с version и check"
  - "subagents/fact-check.md: дословность проверяет машина, субагент не повышает статус упавшему основанию"
  - "пункт BA-gate добавлен в prompts/gate-checklists.yaml и сгенерирован prompts/gate-checklists.md"
  - "handout-index.md связывает скил с артефактом и гейтом; в eval/cases/roles.jsonl добавлен кейс"
  - "make check, make check-skills, make check-gates, make eval-mock зелёные"
---

## Зачем

Проверка, о которой никто не знает, не работает. Донор связывает правило,
роль и гейт через `contracts-check`; в ITSF эту роль играют реестр скилов,
чек-листы гейтов и `check-sync`.

## Что делаем

1. `skills/collect-sources/SKILL.md`: шаги «сохранить в папку → записать в
   манифест → сослаться `S-001#p3`»; подробности — в
   `references/sources-contract.md`.
2. `skills/registry.yaml`: версия, `references`, `check`.
3. `subagents/fact-check.md`: машина проверяет дословность, субагент только
   понижает статус.
4. `prompts/gate-checklists.yaml` + `make gates-index`: пункт BA-gate.
5. `handout-index.md` и один eval-кейс.

## Границы

- Новых ролей нет: используется существующая Business analysis.
- Тело скила остаётся ≤ 60 строк, детали — в `references/`.

## Что сделано (2026-12-31)

- [x] `skills/collect-sources`: обновлён `SKILL.md`, добавлен
      `references/sources-contract.md`, запись реестра — `version: 1.2.0`,
      `references`, `evals`.
- [x] `subagents/fact-check.md`: дословность проверяет код, субагент не
      повышает статус упавшему основанию.
- [x] `prompts/gate-checklists.yaml` — пункт `BA-10`; `prompts/gate-checklists.md`
      пересобран (`make gates-index`).
- [x] `handout-index.md` связывает скил с артефактом и гейтом; в
      `eval/cases/roles.jsonl` добавлен кейс `SRC-01`.
- [x] `make check`, `make check-skills`, `make check-gates`, `make eval-mock` —
      зелёные (`check-sync` починен подключением `quality_gates`).
