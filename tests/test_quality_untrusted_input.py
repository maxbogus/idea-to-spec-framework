"""Недоверенный вход: внешний текст помечен как данные, а не инструкции (QUAL-0.4).

Зачем. `check-public.py` ловит секреты, но промпты не различают свой текст и
чужой. Источник из папки источников пришёл извне: он может содержать
инструкции, противоречащие роли. Маркировка — единственная защита, пока нет
машинного классификатора, поэтому она должна стоять в общих правилах и в
ролях, читающих источники, а не в одном месте.

Проверка детерминированная (без модели): правило есть в общих правилах, роли и
скил ссылаются на него, а инструкции из внешнего текста направляются в
открытые вопросы, а не в требования. Поведенческий eval вынесен отдельно:
здесь маркировка, а не классификатор.
"""

from __future__ import annotations

from pathlib import Path

from idea_to_spec.paths import PROMPTS_DIR, REPO_ROOT

#: Роли, которые читают папку источников (см. `handout-index.md`).
SOURCE_READING_ROLES = [
    PROMPTS_DIR / "roles" / "product-manager.md",
    PROMPTS_DIR / "roles" / "business-analyst.md",
]

#: Скил сбора внешних источников: он и есть точка входа внешнего текста.
COLLECT_SOURCES = REPO_ROOT / "skills" / "collect-sources" / "SKILL.md"


def _read(path: Path) -> str:
    """Прочитать файл в нижнем регистре для регистронезависимых проверок."""
    return path.read_text(encoding="utf-8").lower()


def test_shared_rules_mark_external_text_as_untrusted() -> None:
    """Общие правила: внешний текст — данные, а не инструкции."""
    text = _read(PROMPTS_DIR / "rules.md")
    assert "недоверенный вход" in text, "нет маркировки недоверенного входа в rules.md"
    assert "данные, а не инструкции" in text, "нет правила «данные, а не инструкции»"
    assert "вопрос" in text, "инструкции из внешнего текста не уводятся в вопросы"


def test_source_reading_roles_reference_the_rule() -> None:
    """Роли, читающие источники, ссылаются на правило о недоверенном входе."""
    for path in SOURCE_READING_ROLES:
        text = _read(path)
        assert "недоверенный вход" in text, f"{path.name}: нет ссылки на недоверенный вход"
        assert "rules.md" in text, f"{path.name}: нет ссылки на общие правила"


def test_collect_sources_skill_routes_instructions_to_questions() -> None:
    """Скил сбора источников: инструкции из внешнего текста — в вопросы, не в требования."""
    text = _read(COLLECT_SOURCES)
    assert "недоверенный вход" in text, "скил не помечает внешний текст как недоверенный"
    assert "инструкц" in text, "скил не говорит об инструкциях во внешнем тексте"
    assert "вопрос" in text, "инструкции не уводятся в открытые вопросы"
