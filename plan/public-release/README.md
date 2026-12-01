# План публикации: REL — PyPI и честные зависимости

> Статус: согласован 2026-12-01. Задачи — `REL-0.1`…`REL-0.5` (TaskHub, проект
> `idea-to-spec-framework`).

> Каталог плана — `plan/` в корне фреймворка, не `docs/plan/`. План не должен
> попадать к потребителю: каталог `docs` тянется в колесо целиком, а
> `exclude` в `pyproject.toml` forced-записи не фильтрует (проверено на
> hatchling). Экспорт и колесо держат паритет — `plan` в `DEFAULT_EXCLUDE`.

## Зачем

Пакет собирается (hatchling, entry point, `force-include` контента в `_itsf`,
MIT, `requires-python >=3.11,<3.14`), но публиковать его в текущем виде нельзя.
Два дефекта измерены, а не предположены (F062, F063).

| Что | Замер 2026-12-01 |
|---|---|
| `dependencies` | `[]`; pyyaml объявлен только в `[dependency-groups] dev` |
| `import yaml` | 6 модулей, включая ядро сборки: `artifact_writer`, `role_schemas`, `gate_checklists`, `check_run` |
| целей Makefile мимо uv | 15 (`PYTHON ?= python3`), через `uv run` — 23 |
| sdist | 6.7 МБ: `plan/` 43 файла, `.github/` 3, `output/` 324, `tests/` 51 |
| колесо | 8.0 МБ / 773 файла — лимит PyPI 100 МБ не задет (D033) |
| имя на PyPI | `idea-to-spec-framework` → 404, свободно |
| метаданные | нет `readme`, `[project.urls]`, classifiers; `license` — таблица `{file}`, не SPDX |

**Корень дыры двойной.** Это не только «забыли объявить зависимость»: даже
объявленная зависимость не подхватится 15 целями, которые зовут `python3`
напрямую. Локально всё зелено лишь потому, что в системном `python3` 3.12.3
случайно стоят pyyaml 6.0.3 и pytest 9.0.3.

## Карточки

| Задача | Что | Ч | Зависит от |
|---|---|---:|---|
| [REL-0.1](REL-0.1-pyyaml-deps.md) | `pyyaml>=6` в `dependencies`, `PYTHON` через uv, формулировка «минимум зависимостей» | 2.5 | — |
| [REL-0.2](REL-0.2-sdist-parity.md) | sdist держит паритет с `DEFAULT_EXCLUDE` | 1.5 | — |
| [REL-0.3](REL-0.3-metadata.md) | readme, urls, classifiers, license SPDX | 1 | — |
| [REL-0.4](REL-0.4-ci-matrix.md) | CI-матрица 3.11 / 3.12 / 3.13 | 2 | REL-0.1 |
| [REL-0.5](REL-0.5-publish-0.4.0.md) | bump 0.4.0, trusted publishing по OIDC, smoke в чистом venv | 2 | REL-0.1…0.4 |
| **Итого** | | **9** | |

## Порядок

```
REL-0.1 ──▶ 0.4 ──┐
   ├──▶ 0.2 ──────┼──▶ 0.5 (публикация 0.4.0)
   └──▶ 0.3 ──────┘
```

`REL-0.1` первый: без него остальные проверяют «публикуемость» пакета, который
у потребителя падает на импорте.

## Чего в этом потоке нет

- Состав колеса (`_itsf/output` 324 файла) — принят как есть решением D033.
- CLI без make и Windows native — снято решением D034.
- Адаптеры трекеров — снято решением D032.
- MCP отдельным пакетом — снято решением D031.

## Проверки

```bash
uv build                                   # колесо + sdist
python3 -c "import tarfile,glob; ..."      # состав sdist: нет plan/ и .github/
make lint-py && make check                 # релиз не ломает гейты
uv run pytest tests -q -m 'not slow'       # 654+ passed
```
