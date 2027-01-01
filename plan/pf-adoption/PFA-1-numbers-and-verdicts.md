---
id: PFA-1
title: "PFA-1. Числа с допуском, отрицание, вид отказа и владелец исправления"
type: epic
status: backlog
priority: P2
effort: 8
unit: hours
depends_on: [PFA-0]
tags: [evidence, verdicts, gate, donor-LOC-PF-01]
rice: {R: 5, I: 2, C: 0.9, score: 1.1}
meta:
  donor: LOC-PF-01
  plan: plan/pf-adoption/README.md
  scope: "P1: правила quantities.py, добавленное отрицание, too_short, kind -> owner в validation-report, единый словарь статусов"
  children: "PFA-1.1 ... PFA-1.3"
acceptance_criteria:
  - "все дочерние задачи PFA-1.1 ... PFA-1.3 в статусе done или archived"
  - "make check зелёный; отчёт называет вид отказа и владельца исправления"
---

## Зачем

Дословная цитата — только первый слой проверки. Донор дополнительно сверяет
числа с допуском (`quantities.py`), ловит добавленное отрицание и называет,
**кто чинит** каждый вид отказа (`verdicts.py`: промпт, схема, контекст,
расчёт, проверка). ITSF сейчас сообщает статус, но не вид и не владельца.

## Что делаем

1. `scripts/check_sources.py` — правила чисел: допуск, масштаб, единица;
   `too_short`; добавленное отрицание.
2. `templates/validation-report.md` — колонки «Вид отказа» и «Владелец
   исправления»; в методе — таблица видов.
3. Синхронизировать словарь статусов в `subagents/fact-check.md`,
   `templates/validation-report.md`, `prompts/gate-checklists.yaml`.
4. Записать выбранный порог пересказа в `methods/fact-hypothesis-forecast.md`
   и в промпт субагента (сейчас значения расходятся).

## Границы

- Лемматизация не внедряется: сравнение по точным словам и числам.
- Новый вид отказа без записи в таблице валит тест — как у донора.
