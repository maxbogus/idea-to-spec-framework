"""Контракт OpenAI-совместимого клиента eval (PlusVibe / DeepSeek).

Проверяем без сети: тело запроса OpenAI-формата, разбор ответа (content,
usage, finish_reason), JSON-контракт `call_json` и повтор при `temperature=0`
(его отвергают reasoning-модели).
"""

from __future__ import annotations

import io
import json
import urllib.error
from email.message import Message

import pytest

from idea_to_spec import openai_client
from idea_to_spec.ollama_client import ContextTruncatedError


class _FakeResponse:
    """Поддельный ответ `urlopen` с заданным JSON-телом."""

    def __init__(self, payload: dict[str, object]) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return json.dumps(self._payload).encode()

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def _openai_payload(content: str, finish: str = "stop") -> dict[str, object]:
    return {
        "model": "deepseek-v4-flash-0731:free",
        "choices": [{"message": {"content": content}, "finish_reason": finish}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7},
    }


def test_build_request_openai_shape() -> None:
    """Тело запроса — OpenAI-формат, без Ollama-полей options/think."""
    body = openai_client.build_request(
        "hi",
        {"config": {"model": "deepseek-x", "temperature": 0, "num_predict": 128, "top_p": 1}},
    )
    assert body["model"] == "deepseek-x"
    assert body["messages"] == [{"role": "user", "content": "hi"}]
    assert body["max_tokens"] == 128
    assert body["stream"] is False
    assert "options" not in body
    assert "think" not in body
    assert body["reasoning_effort"] == "none"


def test_build_request_json_mode() -> None:
    """json_mode → response_format json_object (структурный вывод)."""
    body = openai_client.build_request("hi", {"config": {"model": "m", "json_mode": True}})
    assert body["response_format"] == {"type": "json_object"}


def test_parse_reply_extracts_content_and_usage() -> None:
    """Текст берётся из content, reasoning_content игнорируется."""
    reply = openai_client.parse_reply(_openai_payload('{"a": 1}'))
    assert reply.text == '{"a": 1}'
    assert reply.prompt_eval_count == 11
    assert reply.eval_count == 7
    assert reply.done_reason == "stop"


def test_call_json_parses_object(monkeypatch: pytest.MonkeyPatch) -> None:
    """`call_json` возвращает разобранный объект и reply."""
    monkeypatch.setenv("ITSF_OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda request, timeout=0: _FakeResponse(_openai_payload('{"ok": true}')),
    )
    payload, reply = openai_client.call_json("hi", {"config": {"model": "m"}})
    assert payload == {"ok": True}
    assert reply.text == '{"ok": true}'


def test_temperature_zero_retries_with_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """HTTP 400 про temperature → один повтор с temperature=1.0."""
    monkeypatch.setenv("ITSF_OPENAI_API_KEY", "test-key")
    calls: list[dict[str, object]] = []

    def fake_urlopen(request: object, timeout: float = 0) -> _FakeResponse:
        body = json.loads(request.data)  # type: ignore[attr-defined]
        calls.append(body)
        if body["temperature"] == 0:
            raise urllib.error.HTTPError(
                "url", 400, "Bad", Message(), io.BytesIO(b"model doesn't support temperature=0")
            )
        return _FakeResponse(_openai_payload("pong"))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    reply = openai_client.chat("hi", {"config": {"model": "m", "temperature": 0}})
    assert reply.text == "pong"
    assert [c["temperature"] for c in calls] == [0, 1.0]


def test_truncated_reply_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """finish_reason=length → ContextTruncatedError (если не разрешено)."""
    monkeypatch.delenv("ITSF_ALLOW_TRUNCATION", raising=False)
    reply = openai_client.parse_reply(_openai_payload("partial", finish="length"))
    with pytest.raises(ContextTruncatedError):
        openai_client.enforce_context(reply)


def test_build_request_defaults_max_tokens_and_reasoning() -> None:
    """Без num_predict — 8192; reasoning по умолчанию выключен («none»)."""
    body = openai_client.build_request("hi", {"config": {"model": "m"}})
    assert body["max_tokens"] == openai_client.DEFAULT_MAX_TOKENS
    assert body["reasoning_effort"] == "none"


def test_parse_reply_reasoning_tokens() -> None:
    """reasoning_tokens берётся из usage.completion_tokens_details."""
    payload = _openai_payload("pong")
    payload["usage"] = {
        "prompt_tokens": 5,
        "completion_tokens": 30,
        "completion_tokens_details": {"reasoning_tokens": 27},
    }
    reply = openai_client.parse_reply(payload)
    assert reply.reasoning_tokens == 27
    assert reply.eval_count == 30

