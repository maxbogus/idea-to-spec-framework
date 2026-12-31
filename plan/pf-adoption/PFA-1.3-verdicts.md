---
id: PFA-1.3
title: "PFA-1.3. Виды отказа, владелец исправления, единый словарь статусов"
type: subtask
status: ready
priority: P2
effort: 3
unit: hours
depends_on: [PFA-0.5]
parent: PFA-1
tags: [verdicts, gates, donor-LOC-PF-01]
rice: {R: 5, I: 3, C: 0.85, score: 4.25}
meta:
  donor: LOC-PF-01
  plan: plan/pf-adoption/README.md
  epic: PFA-1
acceptance_criteria:
  - "таблица «вид отказа → владелец исправления» записана в methods/fact-hypothesis-forecast.md"
  - "в шаблоне validation-report.md есть колонки «Вид отказа» и «Владелец исправления»"
  - "новый kind без записи в таблице валит тест"
  - "словарь статусов совпадает в fact-check, validation-report и gate-checklists"
  - "порог пересказа зафиксирован одним числом и записан в методе"
---

## Зачем

Отчёт «отклонено, причина прочее» не отвечает на вопрос «что чинить». Донор
(`verdicts.py`) даёт каждому виду отказа владельца: промпт, схема, контекст,
расчёт или проверка. Заодно расхождение словарей статусов перестаёт быть
невидимым.

## Что делаем

1. Таблица видов в методе: `not_found`, `too_short`, `number_mismatch`,
   `negation`, `no_relevant_sources` → владелец.
2. Колонки в шаблоне `validation-report.md`.
3. Тест «каждый вид из кода есть в таблице» (новый вид без записи — падение).
4. Синхронизация статусов: подтверждено / требует проверки / нет данных —
   в субагенте, шаблоне и чек-листах гейтов.
5. Выбор порога пересказа: 0.6 или 0.8, одно число в методе и промпте.

## Границы

- Виды отказа не переводятся на английский: отчёт читает человек.
- Порог пересказа сам по себе здесь не калибруется — только фиксируется.

## Что сделано (2026-12-31)

- [x] `scripts/idea_to_spec/verdicts.py` — таблица `KINDS` (вид → подпись и
      владелец исправления), `label_of`/`fix_of`, константы видов.
- [x] `methods/fact-hypothesis-forecast.md` — таблица видов и порог пересказа
      одним числом `0.8` (он же в `subagents/fact-check.md`).
- [x] `templates/validation-report.md` — колонки «Вид отказа» и «Владелец
      исправления».
- [x] `tests/test_verdict_kinds.py` — новый `kind` без записи в таблице валит
      тест; таблица метода совпадает с кодом.
- [x] Единый словарь статусов: подтверждено / требует проверки / нет данных —
      `допущение` → `требует проверки` в `fact-check.md`, `validation-report.md`,
      `artifact_writer`, `mock_provider`, eval-контрактах FC-01/FC-02 и golden.

**Проверки:** `pytest -m 'not slow and not taskhub'` — 1024 passed (+4);
`make lint-py` — чисто; `make eval-mock` — 44 passed; `make check-prompt-hash`,
`make check-artifact-contract`, `make check-sources-runs` — OK.
