---
id: TRUST-0.5
title: "TRUST-0.5. D5: вопросы Architect и критика в реестре"
type: subtask
status: ready
priority: P2
effort: 0.5
unit: hours
depends_on: [TRUST-0.1]
parent: TRUST
tags: [contract, collector, questions]
rice: {R: 4, I: 3, C: 0.9, score: 21.6}
meta:
  plan: plan/trust/README.md
  epic: TRUST
  finding: F061
acceptance_criteria:
  - "`open-questions.md` включает `architect.open_questions` и `critic.open_questions`"
  - "D5 закрыт: этих полей нет в `dropped_fields`"
  - "тест: вопрос критика попадает в реестр с темой и владельцем"
---

## Зачем

Рецепт `questions` собирает вопросы Product Manager → Business Analyst →
System Analyst. Вопросы Architect и критика в реестр не попадают: они
объявлены долгом D5 (F061 сократил D5 с трёх полей до двух).

Практическая цена измерена в прогонах: критик возвращает `return_to_system`
с новыми находками, а вопроса в реестре нет — диалог не видит, что уже
спрошено и что осталось.

## Что делаем

1. Добавить обе роли в список источников рецепта `questions`.
2. Дедупликация сохраняется: одинаковый вопрос от двух ролей — одна строка.
3. Снять объявления D5 из `dropped_fields`.
4. Тест: вопрос критика в реестре, тема выводится как у остальных ролей.

## Границы

- Полчаса работы — поэтому карточка батчится с `TRUST-0.2`: отдельным заходом
  она поднимает RICE выше фундамента, ничего не ускоряя.
- Тема вопроса остаётся извлечением из текста (первое содержательное слово):
  переход на явное поле — отдельная идея вне плана.
