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

### Разбор провалов (2026-12-30)

- **ORCH-11 — дефект обвязки, не модели.** Финальный ход трёхходового диалога
  обрезался: `finish_reason=length`, 3500 токенов. Цель `eval-llamacpp` не
  задавала `--num-predict` и наследовала лимит Ollama (3500) из шаблона
  `eval/promptfooconfig.yaml`; `llama-server` исполняет `max_tokens` строго.
  `ContextTruncatedError` на диалоговом пути не ловился → провайдер падал с
  «Command failed». Исправлено: `LLAMACPP_MAX_TOKENS ?= 8192` +
  `--num-predict $(LLAMACPP_MAX_TOKENS)` в `eval-llamacpp`. Целевой перезамер
  (`--filter-metadata "dialogue=true"`, concurrency 1) — ORCH-11 PASS
  (`turn4: done_reason=stop`). Полный отчёт `eval-qwen3-8b-llamacpp.json`
  перезапустить тем же замером — он снят до фикса.
- **FC-01 — различие бэкенда, не дрейф промпта.** Перезамер FC на Ollama с
  текущим промптом (с `confidence`): 2/2 PASS. llama.cpp на том же промпте
  сливает статус «нет данных» в «допущение» (нет подстроки «нет данных»).
  Это llama.cpp-специфичный провал, а не регрессия промпта.
- **SA-04 — на llama.cpp прошёл** (на Ollama-отчёте — нет): положительный
  сдвиг по известному провалу Ollama-набора.
- **CRIT-02 — общий известный провал** (в `KNOWN_MODEL_FAILURES`).

### Перезамер после фикса `num-predict` (2026-12-30, вечер UTC)

Полный прогон `eval-llamacpp` с `LLAMACPP_MAX_TOKENS=8192` **не завершился**:
`ORCH-11` turn4 (финальный ход после трёх пар «вопрос → ответ») уходит в
длинное «рассуждение» qwen3:8b (`ITSF_OPENAI_REASONING=default` — `reasoning`
не выключен). До фикса в дампе turn4: `eval_count=3500`, `done_reason=length`,
`content` пуст (все токены — reasoning). С лимитом 8192 модель продолжала
генерировать; HTTP-клиент падает по таймауту 300 с
(`openai_client._post(timeout=300)`), `llama-server` отменяет задачу
(`n_tokens=8653`), promptfoo перезапускает кейс — цикл.

Проверка гипотезы «выключить reasoning» (паритет с Ollama `think:false` и
DeepSeek `reasoning_effort=none`): диалоговое подмножество
(`--filter-metadata "dialogue=true"`, 8 кейсов) с `ITSF_OPENAI_REASONING=none` —
**6/8**. `ORCH-11` turn4 теперь `done_reason=stop` (193 токена, `reasoning=0`),
но `ORCH-11` и `ORCH-09` падают по содержанию: последний ответ заказчика
(«12 месяцев» / «990 ₽») не переносится в ответ роли.

Итог: фикс `num-predict` снял обрезку 3500, но `ORCH-11` на llama.cpp остаётся
нерешённым — с `reasoning=default` лавина токенов в turn4 (>8k → таймаут 300 с),
с `reasoning=none` теряется перенос ответа диалога. Нужна отдельная задача
(таймаут клиента / лимит reasoning / устойчивость кейса). Полный отчёт
`eval-qwen3-8b-llamacpp.json` не перезаписывался (остаётся 41/44 от 2026-12-30).

### Решение ATOM-4.6 (2026-12-30): reasoning выключен в `eval-llamacpp`

**Выбран вариант:** `ITSF_OPENAI_REASONING=none` в цели `eval-llamacpp` (паритет
с Ollama `think:false` и DeepSeek `reasoning_effort=none`). `reasoning=default`
не годится: `ORCH-11` turn4 уходит в reasoning (>8k токенов, `content` пуст) и
упирается в таймаут 300 с (retry-цикл). Основание — замер выше: с `none`
диалог завершается (`turn4: done_reason=stop`, 193 токена, `reasoning=0`).

**Полный прогон с `ITSF_OPENAI_REASONING=none`** (44 кейса, 60 вызовов, без
retry-цикла, ~25 мин):

| Бэкенд | пройдено | доля | провалы |
|---|---:|---:|---|
| llama.cpp, reasoning=none (новый) | 39/44 | 88.6% | PM-02, ORCH-09, ORCH-11, BA-05, GATE-02 |
| llama.cpp, reasoning=default (прежний, 2026-12-30) | 41/44 | 93.2% | FC-01, CRIT-02, ORCH-11 |

Смена режима меняет набор провалов: `FC-01` и `CRIT-02` теперь проходят,
появляются `PM-02`, `ORCH-09`, `BA-05`, `GATE-02`. `ORCH-11` остаётся
провалом и на llama.cpp зафиксирован как известный: с `none` turn4
завершается `stop`, но ответ заказчика «12 месяцев» не попадает в
`assumptions` (роль выводит «Формат подписки — годовая»). На Ollama
(`think:false`) `ORCH-11` проходит (ORCH 13/13 в `eval-qwen3-8b.json`).

## Связанные

- `scripts/idea_to_spec/openai_client.py`, `scripts/run_pipeline.py`,
  `scripts/idea_to_spec/pipeline.py`.
- `Makefile` — `serve-llamacpp`, `eval-llamacpp`, `eval-deepseek`.
- ATOM-4.1..4.3, ADR 0001 (product vs research bench), ADR 0002 (read-only).
