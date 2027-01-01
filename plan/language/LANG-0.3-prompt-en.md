---
id: LANG-0.3
title: "LANG-0.3. Английские промпты (Design B, только язык инструкций) + перезамер qwen3:8b"
type: task
status: ready
priority: P2
effort: 6
unit: hours
depends_on: []
parent: ""
tags: [language, eval, spike, prompts]
rice: {R: 5, I: 4, C: 0.8, score: 2.7}
meta:
  plan: plan/language/README.md
  design: B
acceptance_criteria:
  - "промпт-файлы, которые реально видит модель в eval (prompts/roles, orchestrator.md, subagents, rules.md, gate-checklists, wrapper role-turn), переведены на EN; field names, anchor, пути, S-* и заголовки `## Формат ответа`/`## Формат вывода` сохранены; выход остаётся RU (guardrail «Answer in Russian»)"
  - "make check зелёный (check-prompt-hash, check-artifact-contract, check-method-roles, check-sync)"
  - "make eval qwen3:8b (45 кейсов) даёт pass rate, сравнимый с базой 37/45; решение D041 (go/no-go) записано в ledger"
  - "при no-go ветка не вливается; при go — prompt-hashes перегенерированы"
---

## Зачем

LANG-0.1 проверил только пивот входа (RU→EN→RU) — no-go. Design B проверяет
другую гипотезу: qwen3:8b сильнее в английском, поэтому англоязычные
**инструкции** (промпты ролей, правила, субагенты) поднимут pass rate на том же
наборе из 45 кейсов с русскими golden-ассертами и русским выходом.

## Что делаем

1. Зафиксировать порог go/no-go до прогона (D041).
2. Перевести промпт-файлы, которые модель видит в eval, на английский.
3. `make check` — убедиться, что машинные связки (anchor, поля, хеши) целы.
4. `make eval OLLAMA_MODEL=qwen3:8b` на 45 кейсах → сравнить с 37/45.

## Границы

- Ассерты (`eval/cases/roles.jsonl`) и язык выхода НЕ меняются — одна
  переменная: язык инструкции.
- Нормативные/региональные тексты (152-ФЗ, GDPR, ГОСТ, WCAG) не переводятся.
- Скрипты и комментарии (`scripts/`) — косметика, в метрику не входят.
