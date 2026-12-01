---
id: REL-0.2
title: "REL-0.2. sdist держит паритет с DEFAULT_EXCLUDE"
type: subtask
status: ready
priority: P1
effort: 1.5
unit: hours
depends_on: []
parent: REL
tags: [packaging, release, sdist]
rice: {R: 5, I: 3, C: 0.9, score: 9.0}
meta:
  plan: plan/public-release/README.md
  epic: REL
  finding: F062
acceptance_criteria:
  - "`[tool.hatch.build.targets.sdist]` исключает `plan` и `.github`"
  - "`output/` остаётся в sdist: колесо собирается из архива, и `force-include` его требует"
  - "`uv build --sdist` → в архиве нет `plan/` и `.github/`"
  - "тест собирает sdist и проверяет список верхних каталогов"
  - "в pyproject комментарий: sdist держит паритет с `DEFAULT_EXCLUDE`"
---

## Зачем

Экспорт фреймворка в чужой проект **сознательно** не копирует `plan/` и
`.github/` (`idea_to_spec_framework.py:47`, `DEFAULT_EXCLUDE`), а `README:93`
обещает это потребителю. Сборка sdist это обещание игнорирует.

Измерено `uv build --sdist`: 6.7 МБ, внутри `plan/` 43 файла, `.github/` 3,
`output/` 324, `tests/` 51. Утечки секретов нет — репозиторий публичный.
Дефект в другом: публикуемый артефакт и dev-экспорт расходятся, и «паритет»,
записанный в `pyproject.toml` как свойство пакета, не выполняется (F062).

## Что делаем

1. `[tool.hatch.build.targets.sdist]` → `exclude = ["/plan", "/.github"]`.
2. `output/` **остаётся и в sdist**, вопреки первому предположению. Причина
   измеренная: `pip install <sdist>` собирает колесо из распакованного архива,
   а `force-include` требует `output/` — исключение каталога ломает установку
   из sdist, то есть у потребителя без wheel, а не у автора.
3. Тест: собрать sdist во временный каталог, развернуть список имён,
   проверить отсутствие `plan/` и `.github/`.
4. Комментарий в pyproject: почему исключение совпадает с `DEFAULT_EXCLUDE`.

## Границы

- Состав колеса не трогаем: 8.0 МБ при лимите 100 МБ, `_itsf/output` — часть
  продукта (7 эталонных прогонов как примеры), решение D033.
- `.gitattributes`/`.gitignore`/`LICENSE`/lock-файлы в sdist остаются: без них
  сборка у потребителя невоспроизводима.
