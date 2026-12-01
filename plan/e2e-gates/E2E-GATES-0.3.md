---
id: E2E-GATES-0.3
title: "E2E-GATES-0.3. Машинная проверка машинных пунктов гейта"
type: subtask
status: ready
priority: P1
effort: 6
unit: hours
depends_on: ['E2E-GATES-0.2']
parent: E2E-GATES
tags: [gates, checks, evidence]
rice: {R: 9, I: 6, C: 0.85, score: 7.7}
meta:
  plan: plan/e2e-gates/README.md
  epic: E2E-GATES
acceptance_criteria:
  - "check_run проверяет каждый из 14 машинных пунктов и называет непройденный пункт его id"
  - "SP-08 различает риск требования (колонка «Риск» в functional-requirements.md) и риск в risk-register.md"
  - "SP-05 и SP-06 определяют работу субагентов по разделам validation-report.md, а не по несуществующим файлам"
  - "на каждый пункт — тест с фикстурой прогона"
  - "make check зелёный на всех 7 эталонных прогонах"
---

## Зачем

Гейт-печать ловится контрактом ответа, но не ловится, когда провалы выдуманы: модель заявляет «JTBD не связаны с персонами», цитируя строку `J-1 │ P-1`.

Единственный способ убрать ложь — убрать из модели те пункты, где код уже прав. Тогда вердикт по машинному пункту не может быть выдуман: он вычислен.

## Что делаем

1. Для каждого машинного пункта — правило в `scripts/check_run.py` (или в новом модуле проверки гейтов) + тест.
2. SP-08: условие «есть требование с risk high» берётся из колонки «Риск» `functional-requirements.md`; если таких нет — пункт `na`.
3. SP-05/SP-06: субагенты оставляют след в разделах `validation-report.md`; отдельных файлов `fact-check.md` и `requirements-critic.md` не бывает.
4. Статус машинного пункта подставляется в вердикт (задача 0.5).

## Границы

Правила машинных пунктов — те же, что уже есть в `check_run` (`_check_j_persons`, `_check_fr_criteria`, `_check_nfr_measurability`, `_check_negative_acceptance`, `_check_traceability`, `_check_adr`): дублировать их нельзя, проверка должна быть одна.
