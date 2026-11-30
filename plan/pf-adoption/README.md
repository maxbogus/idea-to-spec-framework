# План переноса подходов product_factory в ITSF

> Статус: согласован 2026-11-30. Задачи — `PFA-0`, `PFA-1`, `PFA-2`
> (TaskHub, проект `idea-to-spec-framework`).

> Каталог плана — `plan/` в корне фреймворка, не `docs/plan/`. План не должен
> попадать к потребителю: каталог `docs` тянется в колесо целиком, а
> `exclude` в `pyproject.toml` forced-записи не фильтрует (проверено на
> hatchling). Экспорт и колесо держат паритет — `plan` в `DEFAULT_EXCLUDE`.

Донор — `LOC-PF-01` (репозиторий `hackathons/product_factory`). У донора
**нет LICENSE**, поэтому переносятся правила и подходы, а реализация пишется
заново на stdlib: ITSF — публичный MIT-пакет с `dependencies = []`.

## Зачем

`subagents/fact-check.md` требует, чтобы цитата-основание встречалась в
источнике дословно, но проверяет это сама модель: она же пишет утверждение,
она же его подтверждает. У донора дословность проверяется кодом, а источник
живёт в папке с манифестом (адрес, дата, хеш, статус). Перенос закрывает
единственную дыру в честности ITSF — самопроверку модели.

## Что берём и куда

| Механизм донора | Где у донора | Куда в ITSF | Задача |
|---|---|---|---|
| Источники в папке + append-only манифест (url, retrieved, kind, sha256, status) | `knowledge_store.py` | `output/<run>/sources/` + `manifest.jsonl` | PFA-0 |
| Дословность цитаты после нормализации | `ground.py`, `sanitize.py` | `scripts/check_sources.py` | PFA-0 |
| Отчёт о пропуске («файл не прочитан, причина») | `materials.py` | вывод `check_sources.py`, `sources/index.md` | PFA-0 / PFA-2 |
| robots.txt как политика сбора | `webfetch.py` | `scripts/record_source.py`, правило в скиле | PFA-0 |
| Числа с допуском и масштабом (тыс/млн/млрд) | `quantities.py` | `check_sources.py` | PFA-1 |
| Три состояния: подтверждено / требует проверки / нет данных | `hypotheses.py`, `conclusion_status` | `fact-check.md`, `validation-report.md`, гейты | PFA-1 |
| Таблица «вид отказа → владелец исправления» | `verdicts.py` | `templates/validation-report.md` | PFA-1 |
| Провенанс документа (хеш манифеста, версия, правило) | `artifacts.py` | шапка `run-report.md`, `check_run` | PFA-2 |
| Пересмотр по хешу данных («основания устарели») | `review.py` | `check_sources.py --review`, `human-oversight-plan.md` | PFA-2 |
| Роль получает только свои методы (экономия контекста) | `knowledge.py` | `handout-index.md` + правило | PFA-2 |

## Что не берём

- Корпус Википедии (172 МБ), `scikit-learn`, `pymorphy3` — ломают контракт
  «ноль зависимостей» и лицензию пакета.
- Конечный автомат, `state`/`journal`/`resume` — ITSF оркестрируется промптом.
- Клиент модели, поиск в интернете, MCP-клиент, MLflow, слайды — полигон
  донора, а не фреймворк.
- Девять ролей целиком — у ITSF свои роли и гейты.
- Код донора как есть — LICENSE нет; правила переписываются на stdlib.

## Порядок работ

1. **PFA-0** — папка источников, манифест, `record_source.py`,
   `check_sources.py`, обвязка (scaffold, skill, гейт, eval).
2. **PFA-1** — числа с допуском, отрицание, вид отказа с владельцем, единый
   словарь статусов.
3. **PFA-2** — провенанс отчёта, пересмотр по хешу, индекс источников.

Правило сессии: одна-две задачи за раз (см. `docs/HANDOFF.md`).

## Декомпозиция

Каждая задача — не больше 3 часов. Эпики PFA-0/1/2 — контейнеры, в очередь
не попадают; исполняются только листья.

| ID | Задача | ч | Зависит |
|---|---|---|---|
| PFA-0.1 | Контракт папки источников и каркас прогона | 2 | — |
| PFA-0.2 | `record_source.py`: манифест, sha256, robots.txt | 3 | PFA-0.1 |
| PFA-0.3 | `check_sources.py`: схема, хеши, ссылки `S-*` | 3 | PFA-0.2 |
| PFA-0.4 | Дословность цитаты после нормализации | 3 | PFA-0.3 |
| PFA-0.5 | Обвязка: скил, гейт, handout-index, eval | 2 | PFA-0.4 |
| PFA-1.1 | Числа: допуск, масштаб, единица | 3 | PFA-0.4 |
| PFA-1.2 | Отрицание и минимальная длина цитаты | 2 | PFA-1.1 |
| PFA-1.3 | Виды отказа, владелец, словарь статусов | 3 | PFA-0.5 |
| PFA-2.1 | Шапка провенанса в отчётах | 3 | PFA-0.2 |
| PFA-2.2 | Пересмотр оснований по хешу | 3 | PFA-2.1 |
| PFA-2.3 | `sources/index.md` из манифеста | 2 | PFA-0.2 |
| PFA-2.4 | Релевантность и «роль получает свои методы» | 3 | PFA-0.5 |

Итого 32 ч. Эпики: 13 + 8 + 11.

## Проверки

```bash
make check                        # полный гейт фреймворка
make check-sources RUN=<run-id>   # появится в PFA-0
make lint-py
uv run pytest tests -q -m 'not slow'
```

Импорт плана в TaskHub (идемпотентно: `created 0, updated N`):

```bash
cd ~/Repositories/taskhub
uv run taskhub import-backlog --project idea-to-spec-framework \
  --path ~/Repositories/frameworks/idea-to-spec-framework/plan --dry-run
```
