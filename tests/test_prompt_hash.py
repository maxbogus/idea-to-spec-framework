"""Механизм целостности промпта: хеш промпта, эхо в ответе, сверка.

Зачем. Промпт роли длинный и при передаче модели может обрезаться (контекстное
окно / ошибка сборки входа). Чтобы прогон не продолжался на усечённом промпте,
каждый промпт роли несёт SHA-256 своего тела: роль возвращает его в поле
`prompt_hash`, следующая роль сверяет с ожидаемым. Несовпадение — «в роль
попал не весь промпт».

Проверяется:
- хеш детерминирован и не зависит от BOM / CRLF;
- правка промпта меняет хеш;
- реестр `prompts/prompt-hashes.json` актуален (сверка `--check`);
- `prompt_hash` объявлен обязательным полем схемы у каждой роли;
- `verify_reported` принимает совпадение и отвергает расхождение.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import prompt_hash as ph

from idea_to_spec.role_schemas import load_schemas, validate_role_payload

REPO_ROOT = Path(__file__).resolve().parent.parent

SCHEMAS = load_schemas(REPO_ROOT)


def _write_role(root: Path, role: str, body: str) -> Path:
    """Создать минимальный корень: схему роли и её промпт."""
    prompt = root / "prompts" / "roles" / f"{role}.md"
    prompt.parent.mkdir(parents=True, exist_ok=True)
    prompt.write_text(body, encoding="utf-8")
    schemas = root / "prompts" / "schemas.yaml"
    schemas.write_text(
        f"version: 1\nroles:\n  {role}:\n    prompt: prompts/roles/{role}.md\n"
        "    fields:\n      prompt_hash: {type: string}\n",
        encoding="utf-8",
    )
    return prompt


def test_normalize_strips_bom_and_crlf() -> None:
    """BOM и CRLF не должны влиять на хеш: нормализация приводит их к LF."""
    assert ph.normalize("\ufeff# Роль\r\nтекст\n") == "# Роль\nтекст\n"


def test_hash_prompt_is_deterministic_and_hex() -> None:
    """Один и тот же файл даёт один и тот же SHA-256 из 64 hex-символов."""
    path = REPO_ROOT / "prompts" / "roles" / "architect.md"
    first = ph.hash_prompt(path)
    second = ph.hash_prompt(path)
    assert first == second
    assert len(first) == 64
    assert all(ch in "0123456789abcdef" for ch in first)


def test_hash_prompt_changes_on_edit(tmp_path: Path) -> None:
    """Правка тела промпта меняет хеш — иначе подпись ничего не значит."""
    path = _write_role(tmp_path, "alpha", "# Роль\n\n## Формат ответа\n")
    before = ph.hash_prompt(path)
    path.write_text("# Роль\n\n## Формат ответа\n\nдобавлено\n", encoding="utf-8")
    assert ph.hash_prompt(path) != before


def test_every_role_schema_requires_prompt_hash() -> None:
    """`prompt_hash` — обязательное поле схемы у каждой роли."""
    for role, schema in SCHEMAS.items():
        assert "prompt_hash" in schema.fields, f"{role}: нет поля prompt_hash"
        assert schema.fields["prompt_hash"].required, f"{role}: prompt_hash не обязателен"
        assert schema.fields["prompt_hash"].type == "string"


def test_validate_payload_requires_prompt_hash() -> None:
    """Ответ роли без prompt_hash — дефект схемы."""
    problems = validate_role_payload("critic", {"open_questions": []}, SCHEMAS)
    assert any("prompt_hash" in problem for problem in problems), problems


def test_manifest_is_current() -> None:
    """Реестр `prompts/prompt-hashes.json` совпадает с текущими промптами."""
    assert ph.check_manifest(REPO_ROOT) == []


def test_manifest_roundtrip_and_stale_detection(tmp_path: Path) -> None:
    """`--write` пишет актуальный реестр; правка промпта делает его устаревшим."""
    path = _write_role(tmp_path, "alpha", "# Роль alpha\n")
    ph.write_manifest(tmp_path)
    assert ph.check_manifest(tmp_path) == []

    path.write_text("# Роль alpha\n\nправка\n", encoding="utf-8")
    problems = ph.check_manifest(tmp_path)
    assert any("alpha" in problem for problem in problems), problems


def test_verify_reported_matches_and_rejects() -> None:
    """`verify_reported` принимает верный хеш и отвергает чужой/неизвестную роль."""
    expected = ph.expected_hashes(REPO_ROOT)
    assert ph.verify_reported("architect", expected["architect"]) is True
    assert ph.verify_reported("architect", "0" * 64) is False
    assert ph.verify_reported("no-such-role", expected["architect"]) is False


def test_cli_check_is_machine_readable() -> None:
    """`--json` отдаёт машинный выход с версией схемы."""
    completed = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "prompt_hash.py"), "--json"],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=REPO_ROOT,
        check=False,
    )
    payload = json.loads(completed.stdout)
    assert payload["schema_version"] == "1"
    assert payload["ok"] is (completed.returncode == 0)
    assert isinstance(payload["problems"], list)
