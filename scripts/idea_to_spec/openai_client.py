"""OpenAI-совместимый клиент для exec-провайдеров eval (PlusVibe / DeepSeek).

Зачем. Оба exec-провайдера (`gated_provider`, `multi_turn_provider`) звали
Ollama напрямую (`/api/chat`). Чтобы сравнить качество промптов на DeepSeek
через PlusVibe (OpenAI-совместимый агрегатор `https://plusvibeapi.ru/v1`),
нужен второй бэкенд с тем же контрактом: `call_guarded` / `call_json`, guard
обрезки ответа и ремонтный повтор невалидного JSON. Переключается переменной
окружения `ITSF_BACKEND=openai` в exec-провайдерах.

Отличия OpenAI-формата от Ollama:
- тело — `{model, messages, temperature, top_p, max_tokens, response_format}`;
- ответ — `choices[0].message.content` (рассуждения в `reasoning_content`
  для текста не берём), `usage.prompt_tokens` / `completion_tokens`,
  `choices[0].finish_reason`;
- «обрезано» — `finish_reason == "length"`.

Env: `ITSF_OPENAI_BASE_URL`, `ITSF_OPENAI_API_KEY` (fallback `PLUSVIBE_API_KEY`
/ `OPENAI_API_KEY`), `ITSF_OPENAI_MODEL`, `ITSF_TRACE`, `ITSF_RAW_DIR`,
`ITSF_JSON_RETRY=0`, `ITSF_ALLOW_TRUNCATION=1`.

Reasoning-модели отвергают `temperature=0` при активном reasoning (litellm),
поэтому при HTTP 400 с упоминанием `temperature` — один повтор с `temperature=1`.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from idea_to_spec.ollama_client import (
    ALLOW_TRUNCATION_ENV,
    JSON_RETRY_ENV,
    REPAIR_SUFFIX,
    ContextTruncatedError,
    config_of,
    extract_json_object,
    write_trace,
)

#: База OpenAI-совместимого API по умолчанию (PlusVibe).
DEFAULT_BASE_URL = "https://plusvibeapi.ru/v1"

#: Модель по умолчанию: бесплатный DeepSeek V4 flash через PlusVibe.
DEFAULT_MODEL = "deepseek-v4-flash-0731:free"

#: Предел вывода OpenAI-бэкенда. Роли отдают длинный JSON (orchestrator ~3–5k
#: токенов); лимит Ollama (3500) обрезал ответ (`finish_reason=length`, пустой
#: content). 8192 — с запасом; переопределяется `num_predict`/`max_tokens`.
DEFAULT_MAX_TOKENS = 8192

#: Ключи окружения, из которых берётся API-ключ (первый непустой).
API_KEY_ENVS: tuple[str, ...] = ("ITSF_OPENAI_API_KEY", "PLUSVIBE_API_KEY", "OPENAI_API_KEY")


class OpenAIHTTPError(RuntimeError):
    """Ответ OpenAI-совместимого API вернул ошибку."""


@dataclass(frozen=True)
class OpenAIReply:
    """Ответ OpenAI-совместимого API вместе с метаданными генерации.

    Attributes:
        text: Текст ответа модели (`choices[0].message.content`).
        model: Идентификатор модели, которой задавали вопрос.
        prompt_eval_count: Токенов промпта (`usage.prompt_tokens`).
        eval_count: Токенов ответа (`usage.completion_tokens`).
        done_reason: Причина остановки (`stop`, `length`, ...).
    """

    text: str
    model: str
    prompt_eval_count: int
    eval_count: int
    reasoning_tokens: int
    done_reason: str


def _param(config: Mapping[str, Any], name: str, fallback: Any, alias: str | None = None) -> Any:
    """Взять параметр из `config` или его alias внутри блока `generation`."""

    if name in config:
        return config[name]
    generation = config.get("generation")
    if alias is not None and isinstance(generation, Mapping):
        return cast(Mapping[str, Any], generation).get(alias, fallback)
    return fallback


def base_url() -> str:
    """Базовый URL OpenAI-совместимого API без завершающего слэша."""

    return (os.environ.get("ITSF_OPENAI_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")


def api_key() -> str:
    """API-ключ из окружения (первый непустой), иначе пустая строка."""

    for name in API_KEY_ENVS:
        value = os.environ.get(name)
        if value:
            return value
    return ""


def build_request(
    prompt: str,
    options: Mapping[str, Any],
    history: Sequence[Mapping[str, str]] | None = None,
) -> dict[str, Any]:
    """Собрать тело запроса к `/chat/completions`."""

    config = config_of(options)
    model = str(config.get("model") or os.environ.get("ITSF_OPENAI_MODEL") or DEFAULT_MODEL)
    messages: list[dict[str, str]] = [dict(message) for message in (history or [])]
    messages.append({"role": "user", "content": prompt})
    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": False,
        "temperature": _param(config, "temperature", 0),
        "top_p": _param(config, "top_p", 1),
        "max_tokens": _param(config, "num_predict", DEFAULT_MAX_TOKENS, "max_tokens"),
    }
    if config.get("json_mode") is True:
        body["response_format"] = {"type": "json_object"}
    # reasoning_effort: по умолчанию «none» — иначе DeepSeek «думает» и съедает
    # весь max_tokens на reasoning_content (content остаётся пустым). Аналог
    # `think: false` у Ollama. Переопределяется config.reasoning_effort или
    # ITSF_OPENAI_REASONING.
    reasoning_effort = config.get("reasoning_effort")
    if reasoning_effort is None:
        reasoning_effort = os.environ.get("ITSF_OPENAI_REASONING", "none")
    if (
        isinstance(reasoning_effort, str)
        and reasoning_effort.strip()
        and reasoning_effort != "default"
    ):
        body["reasoning_effort"] = reasoning_effort
    return body


def parse_reply(payload: Mapping[str, Any], model: str = "") -> OpenAIReply:
    """Разобрать ответ `/chat/completions`, сохранив метаданные."""

    choices = payload.get("choices")
    message: Mapping[str, Any] = {}
    finish_reason = ""
    if isinstance(choices, list) and choices and isinstance(choices[0], Mapping):
        first = cast(Mapping[str, Any], choices[0])
        raw_message = first.get("message")
        if isinstance(raw_message, Mapping):
            message = cast(Mapping[str, Any], raw_message)
        finish_reason = str(first.get("finish_reason") or "")
    usage = payload.get("usage")
    prompt_tokens = 0
    completion_tokens = 0
    reasoning_tokens = 0
    if isinstance(usage, Mapping):
        usage_map = cast(Mapping[str, Any], usage)
        prompt_tokens = int(usage_map.get("prompt_tokens") or 0)
        completion_tokens = int(usage_map.get("completion_tokens") or 0)
        details = usage_map.get("completion_tokens_details")
        if isinstance(details, Mapping):
            reasoning_tokens = int(cast(Mapping[str, Any], details).get("reasoning_tokens") or 0)
    return OpenAIReply(
        text=str(message.get("content") or ""),
        model=str(payload.get("model") or model),
        prompt_eval_count=prompt_tokens,
        eval_count=completion_tokens,
        reasoning_tokens=reasoning_tokens,
        done_reason=finish_reason,
    )


def context_problems(reply: OpenAIReply) -> list[str]:
    """Найти признаки обрезки ответа (серверный контекст не проверяем)."""

    if reply.done_reason in {"length", "max_tokens"}:
        return [
            f"ответ обрезан: finish_reason={reply.done_reason} "
            f"(сгенерировано {reply.eval_count})"
        ]
    return []


def enforce_context(reply: OpenAIReply) -> None:
    """Упасть, если ответ обрезан (если не разрешено окружением)."""

    if os.environ.get(ALLOW_TRUNCATION_ENV) == "1":
        return
    problems = context_problems(reply)
    if problems:
        raise ContextTruncatedError("; ".join(problems))


def _post(body: Mapping[str, Any], url: str | None = None, timeout: float = 300.0) -> dict[str, Any]:
    """Отправить запрос в `/chat/completions`.

    При HTTP 400 с упоминанием `temperature` (reasoning-модель отвергает
    `temperature=0`) — один повтор с `temperature=1.0`.
    """

    target = (url or base_url()) + "/chat/completions"

    def _send(request_body: Mapping[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            target,
            data=json.dumps(request_body).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key()}",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read())
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise OpenAIHTTPError(f"HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise OpenAIHTTPError(f"API недоступен на {target}: {exc}") from exc
        if not isinstance(payload, dict):
            raise OpenAIHTTPError(f"API вернул не объект: {type(payload).__name__}")
        return cast(dict[str, Any], payload)

    try:
        return _send(body)
    except OpenAIHTTPError as exc:
        if "temperature" in str(exc) and body.get("temperature") != 1.0:
            retry_body = dict(body)
            retry_body["temperature"] = 1.0
            return _send(retry_body)
        raise


def chat(
    prompt: str,
    options: Mapping[str, Any],
    history: Sequence[Mapping[str, str]] | None = None,
    url: str | None = None,
    timeout: float = 300.0,
) -> OpenAIReply:
    """Вызвать модель и вернуть текст вместе с метаданными."""

    body = build_request(prompt, options, history)
    payload = _post(body, url=url, timeout=timeout)
    return parse_reply(payload, str(body["model"]))


def record_call(
    prompt: str,
    reply: OpenAIReply,
    options: Mapping[str, Any],
    name: str = "call",
    history: Sequence[Mapping[str, str]] | None = None,
) -> dict[str, Any]:
    """Записать вызов в трейс и сырой дамп, если они включены."""

    config = config_of(options)
    record: dict[str, Any] = {
        "ts": datetime.now(UTC).isoformat(timespec="seconds"),
        "call": name,
        "backend": "openai",
        "model": reply.model,
        "temperature": _param(config, "temperature", 0),
        "prompt_chars": len(prompt),
        "history_messages": len(history or []),
        "prompt_eval_count": reply.prompt_eval_count,
        "eval_count": reply.eval_count,
        "reasoning_tokens": reply.reasoning_tokens,
        "done_reason": reply.done_reason,
        "response_chars": len(reply.text),
        "json_valid": extract_json_object(reply.text) is not None,
        "context_problems": context_problems(reply),
    }
    trace_path = os.environ.get("ITSF_TRACE")
    if trace_path:
        write_trace(record, Path(trace_path))
    raw_dir = os.environ.get("ITSF_RAW_DIR")
    if raw_dir:
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in name) or "call"
        directory = Path(raw_dir)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{safe}-{uuid.uuid4().hex[:8]}.json"
        path.write_text(
            json.dumps(
                {"prompt": prompt, "response": reply.text, "meta": record},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    return record


def call_guarded(
    prompt: str,
    options: Mapping[str, Any],
    history: Sequence[Mapping[str, str]] | None = None,
    name: str = "call",
) -> OpenAIReply:
    """Вызвать модель, записать трейс и проверить, что ответ не обрезан."""

    reply = chat(prompt, options, history)
    record_call(prompt, reply, options, name=name, history=history)
    enforce_context(reply)
    return reply


def call_json(
    prompt: str,
    options: Mapping[str, Any],
    name: str = "call",
) -> tuple[dict[str, Any] | None, OpenAIReply]:
    """Вызвать модель и разобрать ответ как JSON-объект роли.

    При невалидном JSON — один ремонтный повтор (отключается `ITSF_JSON_RETRY=0`).
    """

    reply = call_guarded(prompt, options, name=name)
    payload = extract_json_object(reply.text)
    if payload is not None or os.environ.get(JSON_RETRY_ENV) == "0":
        return payload, reply
    retry_reply = call_guarded(prompt + REPAIR_SUFFIX, options, name=f"{name}-retry")
    return extract_json_object(retry_reply.text), retry_reply


