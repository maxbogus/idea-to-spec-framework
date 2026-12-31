# Validation Report — auto-006

> Что подтверждено, что осталось допущением, что отклонено fact-check.

## Итог

- Всего утверждений: 8
- Подтверждено: 4
- Допущения: 3
- Нет данных: 1

## Находки

| # | Утверждение | Статус | Причина | Где в спеке |
|---|---|---|---|---|
| 1 | Baseline метрики успеха | допущение | Не задан во входе (Q-2) | brief.md, business-requirements.md |
| 2 | SLA p95 ≤ 3 с / uptime ≥ 99.5% | допущение | Целевой порог, baseline нет | NFR-1, NFR-5 |
| 3 | Retention ПДн 12 мес после удаления | допущение | Не подтверждено источником | NFR-6, spec.md §6 |
| 4 | Внешние источники обновляются периодически | нет данных | Q-3 открыт | FR-12 |
| 5 | Отдельные тарифы/домены модуля | нет данных | Не применимо (BA-07 na) | business-requirements.md |
| 6 | Контур B2B РФ и 2 архетипа клиентов | подтверждено | S-001 (контур); S-002 лист 03_Профиль клиента | brief.md, spec.md §1 |
| 7 | Региональный эффект и климатический риск | подтверждено | S-002 листы 02_Эффект признак×регион, 05_Климат риск-индекс | FR-8, spec.md §9 |
| 8 | Ноу-хау (h2, маркеры) клиенту не раскрывается | подтверждено | S-001 Блок 3 | FR-4, spec.md §6 |

## Противоречия

| Что с чем | Ось (направление / величина) | Решение |
|---|---|---|
| FR-4 ↔ FR-10 | раскрытие vs прозрачность: сырые h2 против требования прозрачности | Показывать категорию уверенности и основание без сырых h2; зафиксировано в AC-19 и FR-4 |
| FR-1 ↔ FR-13 | приоритизация vs профиль клиента: горизонт меняет порядок | Профиль клиента — явный фактор ранжирования (FR-13) и помечается в обосновании |
| FR-5 ↔ FR-8 | стартовая рекомендация без истории vs региональный эффект | При отсутствии истории уверенность понижается явно (FR-5), эффект берётся из каталога/внешних рядов (FR-8) |

## Что исправить в спеке

- [x] Развести раскрытие и прозрачность (FR-4 ↔ FR-10) через категорию уверенности
- [x] Зафиксировать профиль клиента как фактор ранжирования (FR-13)
- [x] Пометить пониженную уверенность для нового клиента (FR-5)
- [ ] Закрыть Q-3 (периодичность внешних источников)

## Следующий шаг для человека

- Валидировать первым: контур и 2 архетипа клиентов (Q-1), baseline метрики успеха (Q-2)
- До Spec-gate закрыть: состав раскрываемых агрегатов (Q-4) и периодичность внешних источников (Q-3)

## Гейты

> Вердикт отдельного вызова гейта (`prompts/roles/gate-reviewer.md`): по записи на каждый пункт чеклиста. Проверка — `make check-gate FILE=output/auto-006/validation-report.md`.

| Гейт | Статус | Проваленные пункты (id) | Куда возврат |
|---|---|---|---|
| BA-gate | passed | — | — |
| SA-gate | passed | — | — |
| Spec-gate | passed | — | — |

```json
{"gate": "BA-gate", "status": "passed", "checks": [{"id": "BA-01", "status": "pass", "evidence": "brief.md: раздел «Вопрос»; business-requirements.md: AS-IS/TO-BE"}, {"id": "BA-02", "status": "pass", "evidence": "brief.md: «Цель» и признак успеха; business-requirements.md: BAC-1..BAC-5 (baseline — допущение Q-2)"}, {"id": "BA-03", "status": "pass", "evidence": "personas.md: P-1..P-4; brief.md: контур B2B РФ"}, {"id": "BA-04", "status": "pass", "evidence": "подтверждено машинной проверкой check_run.py"}, {"id": "BA-05", "status": "pass", "evidence": "jtbd.md: J-1..J-6 связаны с результатом; business-requirements.md: MoSCoW"}, {"id": "BA-06", "status": "pass", "evidence": "business-requirements.md: раздел «Приоритезация скоупа (MoSCoW)»"}, {"id": "BA-07", "status": "na", "reason": "домены/тарифы не применимы: модуль входит в клиентский интерфейс платформы, отдельные тарифы не описаны [HYPOTHESIS: Q-1]", "evidence": ""}, {"id": "BA-08", "status": "pass", "evidence": "brief.md: раздел «Ограничения»; business-requirements.md: раздел «Контур»"}, {"id": "BA-09", "status": "pass", "evidence": "подтверждено машинной проверкой check_run.py"}, {"id": "BA-10", "status": "pass", "evidence": "внешние источники оформлены ссылками S-* со статусом «требует проверки»"}], "missing": [], "return_to": ""}
```

```json
{"gate": "SA-gate", "status": "passed", "checks": [{"id": "SA-01", "status": "pass", "evidence": "use-cases.md: UC-1..UC-6"}, {"id": "SA-02", "status": "pass", "evidence": "подтверждено машинной проверкой check_run.py"}, {"id": "SA-03", "status": "pass", "evidence": "nonfunctional-requirements.md: NFR-1..NFR-7"}, {"id": "SA-04", "status": "pass", "evidence": "spec.md §5 «Интеграции»"}, {"id": "SA-05", "status": "pass", "evidence": "spec.md §6 «Данные и безопасность»; NFR-2, NFR-3, NFR-6"}, {"id": "SA-06", "status": "pass", "evidence": "подтверждено машинной проверкой check_run.py"}, {"id": "SA-07", "status": "pass", "evidence": "подтверждено машинной проверкой check_run.py"}, {"id": "SA-08", "status": "pass", "evidence": "nonfunctional-requirements.md: NFR-4 WCAG 2.1 AA"}, {"id": "SA-09", "status": "pass", "evidence": "подтверждено машинной проверкой check_run.py"}, {"id": "SA-10", "status": "pass", "evidence": "подтверждено машинной проверкой check_run.py"}, {"id": "SA-11", "status": "pass", "evidence": "functional-requirements.md: Compliance (152-ФЗ ст.19); spec.md §6"}, {"id": "SA-12", "status": "na", "reason": "домен не high-risk (не медицина/финансы/госуслуги); отдельный OWASP-чеклист не применялся", "evidence": ""}, {"id": "SA-13", "status": "pass", "evidence": "spec.md §9: «Модель угроз (STRIDE)» для FR-4 и FR-6"}, {"id": "SA-14", "status": "pass", "evidence": "spec.md §6: классификация данных (публичные/внутренние/конфиденциальные/ПДн)"}, {"id": "SA-15", "status": "pass", "evidence": "spec.md §6: шифрование TLS 1.2+ при передаче и at rest"}], "missing": [], "return_to": ""}
```

```json
{"gate": "Spec-gate", "status": "passed", "checks": [{"id": "SP-01", "status": "pass", "evidence": "spec.md §1–§19 заполнены; §11, §13–§17 явно «не применимо»"}, {"id": "SP-02", "status": "pass", "evidence": "подтверждено машинной проверкой check_run.py"}, {"id": "SP-03", "status": "pass", "evidence": "подтверждено машинной проверкой check_run.py"}, {"id": "SP-04", "status": "pass", "evidence": "подтверждено машинной проверкой check_run.py"}, {"id": "SP-05", "status": "pass", "evidence": "подтверждено машинной проверкой check_run.py"}, {"id": "SP-06", "status": "pass", "evidence": "подтверждено машинной проверкой check_run.py"}, {"id": "SP-07", "status": "pass", "evidence": "open-questions.md Q-1..Q-6 (допущение/открыт); пометки [HYPOTHESIS: Q-n] в артефактах"}, {"id": "SP-08", "status": "pass", "evidence": "подтверждено машинной проверкой check_run.py"}, {"id": "SP-09", "status": "pass", "evidence": "подтверждено машинной проверкой check_run.py"}, {"id": "SP-10", "status": "pass", "evidence": "spec.md §6 (152-ФЗ, data residency РФ); NFR-6; FR-6; GDPR/PIPL/HIPAA не применимы — контур РФ"}], "missing": [], "return_to": ""}
```

