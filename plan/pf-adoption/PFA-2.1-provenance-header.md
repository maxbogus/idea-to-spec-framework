---
id: PFA-2.1
title: "PFA-2.1. Шапка провенанса в отчётах прогона"
type: subtask
status: ready
priority: P3
effort: 3
unit: hours
depends_on: [PFA-0.2]
parent: PFA-2
tags: [provenance, report, donor-LOC-PF-01]
rice: {R: 4, I: 2, C: 0.9, score: 2.4}
meta:
  donor: LOC-PF-01
  plan: plan/pf-adoption/README.md
  epic: PFA-2
acceptance_criteria:
  - "в шаблонах run-report.md и validation-report.md есть шапка: версия фреймворка, sha256 манифеста источников, sha256 промптов"
  - "check_run предупреждает при отсутствии шапки у нового прогона и пропускает старые"
  - "тесты на оба случая зелёные"
---

## Зачем

По отчёту нельзя понять, каким кодом и какими промптами получен вердикт:
документ не воспроизводим. Донор (`artifacts.py:provenance`) пишет в документ
хеш журнала, число шагов и правило счёта — и отличает запись прогона от
перепроверки сегодняшним кодом.

## Что делаем

1. Шапка в `templates/run-report.md` и `templates/validation-report.md`:
   версия, `sha256` манифеста, `sha256` промптов ролей, дата.
2. `scripts/check_run.py`: нет шапки у прогона с `sources/` — предупреждение;
   старые прогоны без `sources/` — skip.
3. Тесты: прогон со шапкой, без шапки, старый формат.

## Границы

- Шапка не заменяет ссылку на коммит в traceability-матрице.
- Хеш журнала появится, только если в ITSF будет журнал; здесь — манифест и
  промпты.

## Что сделано (2026-12-31)

- [x] Шапка провенанса в `templates/run-report.md` и `templates/validation-report.md`
      (версия фреймворка, sha256 манифеста источников, sha256 промптов, дата).
- [x] `check_run` предупреждает при отсутствии шапки у нового прогона (`sources/`
      есть) и пропускает старые (без `sources/`).
- [x] Тесты на оба случая: `tests/test_provenance.py`.
