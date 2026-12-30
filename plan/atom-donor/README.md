# План: заимствования из atom-frontend-audit-agent (ATOM)

> Статус: согласован 2026-12-30. Фаза −1 (регистрация фаз в TaskHub) — выполнена.
> Задачи — в TaskHub, проект `idea-to-spec-framework`, `meta.external_id = ATOM-*`.

## Зачем

`atom-frontend-audit-agent` — соседний многоагентный аудитор фронтенда, который
сам брал контракты из `idea-to-spec-framework` (его ADR 0001, donor
`LOC-ITSF-01`). В обратную сторону из него переносятся проверенные практики,
которых у нас нет. Доменно чужие части (коллекторы кода, Node/TS-стек, ONNX,
WASM, gitleaks/jscpd) не берём.

Главный вывод: донорство двустороннее — `pipeline/stages/gates/return_to`,
`prompt-hashes.json`, `schemas.json`, `quality-gates` у них уже повторяют наши
контракты, поэтому переносим только то, что реально ново.

## Фазы

| Фаза | ID | Что | Приоритет |
|---|---|---|---|
| 1 | ATOM-1 | ADR-процесс + prompt-injection isolation | P0 |
| 2 | ATOM-2 | confidence enum + read-only контракт | P1 |
| 3 | ATOM-3 | eval (seeded-defects/parity) + конвенции экспорта | P2 |
| 4 | ATOM-4 | llama.cpp как альтернатива Ollama | P1 |

## Карточки

### Фаза 1 — P0

| Задача | Что | Ч |
|---|---|---:|
| ATOM-1.1 | ADR-процесс: `docs/adr/` + шаблон с «триггером пересмотра» | 3 |
| ATOM-1.2 | Prompt-injection isolation + `sanitize` payload + injection-фикстура | 5 |

### Фаза 2 — P1

| Задача | Что | Ч |
|---|---|---:|
| ATOM-2.1 | `confidence ∈ {confirmed,suspected,unknown}` в fact-check/critic + hallucination-log | 3 |
| ATOM-2.2 | ADR: read-only контракт для tool-capable транспортов (`toolFilter.readOnly`) | 1.5 |

### Фаза 3 — P2

| Задача | Что | Ч |
|---|---|---:|
| ATOM-3.1 | Eval: seeded-defects фикстура + parity-отчёт (роль vs прямой чек) | 4 |
| ATOM-3.2 | Конвенция RICE/estimate_hours/priority + BACKLOG-зеркало в taskhub-export | 1.5 |

### Фаза 4 — llama.cpp как альтернатива Ollama

Основание — ADR 0008 донора: `llama-server` (llama.cpp) говорит на
OpenAI-совместимом `/v1/chat/completions` (GGUF `qwen3:8b` Q4_K_M,
`--ctx-size 16384 -fa on`) и подключается без нового транспорта.

| Задача | Что | Ч |
|---|---|---:|
| ATOM-4.1 | Аудит Ollama-coupling в provider-абстракции (Makefile, promptfoo, провайдеры) | 1.5 |
| ATOM-4.2 | Подключить `llama-server` (OpenAI-compat `/v1`) как LLM-бэкенд | 4 |
| ATOM-4.3 | Eval/parity llama.cpp vs Ollama + Makefile-цели (`serve-llamacpp`/`eval-llamacpp`) | 3 |
| ATOM-4.4 | ADR: LLM-бэкенд Ollama vs llama-server (+ триггер пересмотра) | 1.5 |

## Проверки

```bash
make check
make eval-mock
```
