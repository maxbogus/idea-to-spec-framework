# Data Mapping — auto-006

> Field-level маппинг поле-в-поле для потоков данных модуля. `PII` — персональные данные: отмечаются явно.
> Связь с `spec.md` §12 «Происхождение данных».

## Маппинг данных

| Source field | Source type | Transform | Target field | Target type | PII |
|---|---|---|---|---|---|
| client_profile.regions | array<string> | trim + нормализация кода региона (ЦЧР/ЮГ/ПВЛ/ЗСБ/УРЛ) | client.regions | array<varchar(8)> | нет |
| client_profile.free_budget_rub | number | приведение к млн ₽, округление до 0.1 | client.free_budget_mrub | numeric(6,1) | нет |
| client_profile.horizon_years | number | as is | client.horizon_years | integer | нет |
| orders.order_id | string | as is | orders.order_id | varchar(16) | нет |
| orders.crop_trait | string | сопоставление с каталогом (trait_id) | orders.trait_id | varchar(8) | нет |
| catalog.trait_h2 | number | только внутренний слой; в клиентский API не выводится | internal.trait_h2 | numeric(4,2) | нет |
| catalog.marker_count | number | агрегация в категорию уверенности | client.achievable_confidence | varchar(16) | нет |
| users.full_name | string | as is | users.full_name | varchar(200) | да |
| users.email | string | trim + lowercase | users.email | varchar(320) | да |
| external.climate_series | table | агрегация по региону и году (ΔГТК, волатильность) | region.climate_risk | jsonb | нет |

> Связь с `spec.md` §12 «Происхождение данных»: §12 описывает потоки на уровне систем, эта таблица — на уровне полей.
