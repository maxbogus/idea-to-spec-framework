"""llama.cpp (llama-server) как альтернатива Ollama через OpenAI-compat (ATOM-4).

Проверки детерминированные (без установленного llama-server):

1. `openai_client.call_json` работает против OpenAI-совместимого
   `/v1/chat/completions` (формат ответа llama-server).
2. `run_pipeline._role_transport` выбирает OpenAI-бэкенд по `ITSF_BACKEND=openai`
   и отдаёт `ModelReply` (значит, llama-server подключается без транспорта).
3. Makefile содержит цели `serve-llamacpp`/`eval-llamacpp`, ADR 0003 описан.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from idea_to_spec import openai_client
from idea_to_spec.paths import REPO_ROOT

#: Ответ роли, который фейковый llama-server вернёт в `message.content`.
ANSWER = {"prompt_hash": "x", "problem_statement": "ok"}
MODEL = "llama-test"


class _Handler(BaseHTTPRequestHandler):
    """Фейковый OpenAI-совместимый сервер (как llama-server `/v1`)."""

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        body = {
            "model": MODEL,
            "choices": [
                {
                    "message": {"content": json.dumps(ANSWER, ensure_ascii=False)},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args: Any) -> None:
        """Не засорять вывод теста логами HTTP-сервера."""


@pytest.fixture()
def fake_llamacpp(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Поднять фейковый OpenAI-compat сервер и настроить окружение."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}/v1"
    monkeypatch.setenv("ITSF_BACKEND", "openai")
    monkeypatch.setenv("ITSF_OPENAI_BASE_URL", base)
    monkeypatch.setenv("ITSF_OPENAI_MODEL", MODEL)
    monkeypatch.setenv("ITSF_OPENAI_REASONING", "default")
    for name in ("ITSF_TRACE", "ITSF_RAW_DIR", "ITSF_JSON_RETRY"):
        monkeypatch.delenv(name, raising=False)
    try:
        yield base
    finally:
        server.shutdown()
        server.server_close()


def test_openai_client_talks_to_openai_compat_endpoint(fake_llamacpp: str) -> None:
    """OpenAI-compat `/v1/chat/completions` (формат llama-server) разбирается."""
    assert fake_llamacpp.endswith("/v1")
    payload, reply = openai_client.call_json("hi", {"config": {"model": MODEL}})
    assert payload == ANSWER
    assert reply.model == MODEL


def test_run_pipeline_transport_uses_openai_backend(fake_llamacpp: str) -> None:
    """`_role_transport` с `ITSF_BACKEND=openai` идёт в OpenAI-compat бэкенд."""
    scripts = str(REPO_ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import run_pipeline

    assert os.environ.get("ITSF_BACKEND") == "openai"
    transport = run_pipeline._role_transport({"config": {"model": MODEL}})
    reply = transport("hi")
    assert json.loads(reply.text) == ANSWER
    assert reply.model == MODEL


def test_makefile_exposes_llamacpp_targets() -> None:
    """Makefile содержит цели serve-llamacpp и eval-llamacpp."""
    text = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    assert "serve-llamacpp:" in text
    assert "eval-llamacpp:" in text
    assert "llama-server" in text


def test_adr_0003_exists_and_has_revisit_trigger() -> None:
    """ADR о выборе LLM-бэкенда описывает llama-server и триггер пересмотра."""
    adr = REPO_ROOT / "docs" / "adr" / "0003-llm-backend-ollama-vs-llamacpp.md"
    assert adr.is_file(), "нет ADR 0003"
    text = adr.read_text(encoding="utf-8")
    assert "llama-server" in text
    assert "Триггер пересмотра" in text


def test_llamacpp_binary_is_optional() -> None:
    """llama-server — опциональный бэкенд (в среде может отсутствовать)."""
    # Тест фиксирует контракт: отсутствие бинаря не ошибка проверок, а повод
    # цели serve-llamacpp подсказать установку (путь задаётся LLAMACPP_BIN).
    text = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    assert "LLAMACPP_BIN" in text
    assert "command -v" in text


def test_eval_llamacpp_passes_num_predict() -> None:
    """eval-llamacpp передаёт --num-predict, а не наследует 3500 Ollama.

    Регрессия ORCH-11 (2026-12-30): финальный ход трёхходового диалога
    обрезался по `finish_reason=length` (3500 токенов), потому что цель не
    задавала `--num-predict` и наследовала лимит Ollama из шаблона
    `eval/promptfooconfig.yaml`. Лимит llama.cpp должен быть больше 3500.
    """
    import re

    text = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    default = re.search(r"^LLAMACPP_MAX_TOKENS\s*\?=\s*(\d+)", text, re.MULTILINE)
    assert default, "нет переменной LLAMACPP_MAX_TOKENS с числовым значением"
    assert int(default.group(1)) > 3500, "лимит вывода llama.cpp должен быть больше 3500"

    start = text.index("eval-llamacpp:")
    tail = text[start:]
    end = tail.find("\n\n")
    block = tail if end == -1 else tail[:end]
    assert "--num-predict" in block, "eval-llamacpp не передаёт --num-predict"
    assert "LLAMACPP_MAX_TOKENS" in block, "eval-llamacpp не использует LLAMACPP_MAX_TOKENS"
