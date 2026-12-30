# ADR 0003 — LLM-бэкенд: Ollama vs llama.cpp (llama-server)

- **Статус:** Accepted (2026-12-30)
- **Задача:** ATOM-4.4
- **Контекст:** Локальный LLM-бэкенд — Ollama (`qwen3:8b` через `/api/chat`).
  Нужна альтернатива без обвязки Ollama: `llama.cpp` `llama-server` говорит на
  OpenAI-совместимом `/v1/chat/completions`.

## Контекст

- В репозитории уже есть OpenAI-совместимый транспорт
  (`scripts/idea_to_spec/openai_client.py`) — он используется для PlusVibe
  (`make eval-deepseek`, `ITSF_BACKEND=openai`).
- `llama-server` отдаёт `/v1/chat/completions` (OpenAI-формат) и не требует
  демона Ollama; локально на 8 ГБ VRAM `qwen3:8b` Q4_K_M работает впритык
  (`--ctx-size 16384 -fa on`).
- `llama-server` в стандартной поставке не гарантирован (бинарь ставится
  отдельно, нужен GGUF), поэтому Ollama остаётся дефолтом.

## Решение

- **llama.cpp — альтернативный локальный бэкенд без нового транспорта:**
  `ITSF_BACKEND=openai` + `ITSF_OPENAI_BASE_URL=http://localhost:8080/v1` +
  `ITSF_OPENAI_MODEL=<модель>`. Тот же `openai_client`, что у PlusVibe.
- Транспорты ролей и гейтов (`run_pipeline`, `pipeline._ollama_call`) выбирают
  бэкенд по `ITSF_BACKEND` (по умолчанию — Ollama).
- Makefile: `make serve-llamacpp` (поднять `llama-server`,
  `LLAMACPP_MODEL_PATH=<gguf>`) и `make eval-llamacpp` (eval через OpenAI-compat).
- Ollama остаётся значением по умолчанию до подтверждённого паритета.

## Последствия

- **+** Нет второго транспорта: OpenAI-compat уже есть и покрыт тестами.
- **+** Уход от обвязки Ollama, переносимость (один бинарь + GGUF).
- **−** Нужно ставить `llama-server` и готовить GGUF; в CI/на чистой машине
  без бинаря цель `serve-llamacpp` честно падает с сообщением.
- **−** Дефолт не меняем, пока `eval-llamacpp` не покажет паритет/выигрыш.
- **Триггер пересмотра:** если `eval-llamacpp` подтвердит паритет (pass-rate)
  и/или выигрыш по скорости — сделать llama.cpp дефолтом; если Ollama будет
  удалён из стека — пересмотреть тексты и цели, завязанные на `/api/chat`.

## Замер (2026-12-30)

GPU: RTX 5060 Laptop 8 ГБ; `qwen3:8b` Q4_K_M, `--ctx-size 16384 -fa on`, роль
`critic` на фикстуре `seeded-defects`:

| Бэкенд | ok | tokens (in/out) | время | tok/s | findings | confidence |
|---|---|---|---:|---:|---:|---|
| llama.cpp `llama-server` (CUDA, `-ngl 99`) | true | 3435 / 1001 | 37.3 с | 26.8 | 4 | есть |
| Ollama `qwen3:8b` (GPU) | true | 3444 / 654 | 29.9 с | 21.9 | 4 | есть |

Оба бэкенда вернули валидный JSON роли за одну попытку; llama.cpp чуть быстрее.
Это смоук-паритет на одной роли.

### Полный eval (44 кейса, 2026-12-30)

| Бэкенд | отчёт | пройдено | доля | провалы |
|---|---|---:|---:|---|
| llama.cpp `llama-server` | `docs/evaluation/eval-qwen3-8b-llamacpp.json` | 41/44 | 93.2% | FC-01, CRIT-02, ORCH-11 |
| Ollama `qwen3:8b` (отчёт 2026-11-27) | `docs/evaluation/eval-qwen3-8b.json` | 42/44 | 95.5% | CRIT-02, SA-04 |

Оговорка: Ollama-отчёт снят до требования `confidence` в CRIT/FC, поэтому
сравнение близкое, но не строго на одном наборе. llama.cpp: дисциплина
факт/гипотеза 8/8 (100%), попадание в контракт F1 97.5%.

## Связанные

- `scripts/idea_to_spec/openai_client.py`, `scripts/run_pipeline.py`,
  `scripts/idea_to_spec/pipeline.py`.
- `Makefile` — `serve-llamacpp`, `eval-llamacpp`, `eval-deepseek`.
- ATOM-4.1..4.3, ADR 0001 (product vs research bench), ADR 0002 (read-only).
