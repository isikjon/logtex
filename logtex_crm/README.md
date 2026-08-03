# logtex_crm

Кастомное Frappe-приложение: кастомизация и интеграции **Frappe CRM** для logtex
(заказ Kwork #63535668). Реализует ТЗ `TZ_Frappe_CRM`: поля, пайплайны, телефония Zadarma,
голосовые боты Retell AI (входящие + исходящие), Quote Request, уведомления менеджерам.

> Полный контекст и дорожная карта — в `../IMPLEMENTATION_PLAN.md`.

---

## Что делает приложение

| Модуль | Файлы | Что реализует |
|---|---|---|
| Кастомные поля | `setup/custom_fields.py` | Все поля из ТЗ на Lead/Deal/Contact/Organization/Call Log/Task/Note + теневые «Bot Suggested» |
| Пайплайны | `setup/pipelines.py` | 4 пайплайна из ТЗ (поле `pipeline` + сид статусов/источников) |
| Настройки | `doctype/logtex_crm_settings` | Секреты Zadarma/Retell + маппинг «номер → Project/Agent» |
| Телефония | `api/zadarma.py` | Webhook звонков → Call Log, матчинг по номеру, автосоздание Lead, click-to-call, записи |
| Retell (in) | `api/retell.py` | Post-call webhook: Сценарий 1 (новый) / Сценарий 2 (Bot Suggested + ревью + ToDo) |
| Retell (out) | `api/retell.py` + `doctype/call_campaign` | Кнопка «Запустить» → Batch Call API, синк статусов |
| Quote Request | `doctype/quote_request` | Товарный запрос → уведомление → ручная конвертация в Deal |

---

## Требования

- Frappe Framework **v15**
- Приложение **frappe/crm** (Frappe CRM), установленное на том же сайте
- Публичный домен + HTTPS (webhooks Zadarma/Retell работают только по https)

---

## Установка

```bash
# в каталоге frappe-bench
bench get-app crm            # если Frappe CRM ещё не установлен
bench get-app logtex_crm <путь-или-git-url>

bench --site <site> install-app crm        # если ещё не поставлен
bench --site <site> install-app logtex_crm
bench --site <site> migrate
bench restart
```

`after_install` / `after_migrate` **идемпотентно** создают: кастомные поля, статусы пайплайнов,
справочник источников, singleton настроек. Повторный `migrate` безопасен.

---

## Настройка после установки

### 1. Секреты и маппинг номеров
Desk → **Logtex CRM Settings**:
- Включить Zadarma / Retell, вписать API-ключи и webhook-секреты.
- `From-номер по умолчанию` для исходящих.
- Таблица **Number Map** — строки маппинга, напр.:

  | Phone Prefix / DID | Project | Entity | Retell Agent ID | Language |
  |---|---|---|---|---|
  | +48 | Amwals | HABA | agent_pl_xxx | PL |
  | +1  | Amwals | AMWALS | agent_us_xxx | EN |

### 2. Регистрация webhook’ов
- **Zadarma** (ЛК → Интеграции / API → уведомления о звонках):
  `https://<домен>/api/method/logtex_crm.api.zadarma.webhook`
- **Retell** (dashboard → webhook):
  `https://<домен>/api/method/logtex_crm.api.retell.post_call`

### 3. Отображение полей в UI Frappe CRM
Кастомные поля доступны в Desk сразу. В новом Vue-интерфейсе Frappe CRM их нужно добавить в
боковую панель карточки через **CRM → Settings → (Lead/Deal) side panel / fields layout**.

### 4. Роли
Стандартное разграничение доступа Frappe CRM. При необходимости ограничить менеджеров по `Project` —
через **User Permissions** на значение поля Project.

---

## Принятые проектные решения

- **Пайплайны:** Frappe CRM имеет единый набор статусов, поэтому 4 пайплайна реализованы полем
  `pipeline` (Select) + суперсетом статусов; kanban фильтруется по `pipeline`. Финальная раскладка
  колонок — в UI. Пайплайн «Strategic Sourcing Services» — заготовка стадий (в ТЗ не определены), см.
  `TODO(logtex)` в `setup/pipelines.py`.
- **АТС:** только **Zadarma** (Asterisk не подключаем — номера и IVR уже на Zadarma).
- **Транскрипт:** поле `transcript` (Long Text) в Call Log + `recording_url`.
- **Country:** `Link → Country` (встроенный полный список стран).
- **Защита данных от бота:** для существующих контактов бот пишет только в `bot_suggested_*` +
  `bot_review_status = Не проверено` и шлёт ToDo менеджеру. Канонические поля не трогаются.
- **WhatsApp Business:** поля-заглушки есть; интеграция вынесена в отдельную фазу (нужен верифиц.
  Meta-аккаунт).

---

## ⚠️ Важно: имена стандартных полей Frappe CRM

Код ссылается на стандартные поля CRM (`mobile_no`, `phone`, `organization`, `reference_docname`,
`status`, поля `CRM Call Log`) через `meta.has_field()` — то есть **не падает**, если поля нет.
Но при первом деплое стоит сверить фактические имена с установленной версией Frappe CRM
(они иногда меняются между релизами) и при необходимости поправить в:
`api/utils.py`, `api/zadarma.py`, `api/retell.py`, `setup/custom_fields.py`.

---

## Проверка (после настройки)

1. **Входящий Zadarma** на известный номер → появился `CRM Call Log`, привязан к карточке, обновилась `Last Contact Date`.
2. **Входящий с нового номера** → создался `CRM Lead` с `Project` по маппингу.
3. **Retell post-call (новый номер)** → Lead заполнен данными бота (Сценарий 1).
4. **Retell post-call (существующий)** → заполнены `Bot Suggested *`, `Bot Review Status = Не проверено`, менеджеру пришёл ToDo.
5. **Call Campaign** → кнопка «Запустить обзвон» → задачи ушли в Retell, статус `Running`.
6. **Quote Request** → создаётся с уведомлением, кнопка «Конвертировать в Deal» создаёт сделку на стадии «Quote/Sample Sent».

---

## Вне scope этого приложения (инфраструктура/отдельные фазы)

- Провижининг VPS, установка bench/Frappe/CRM, домен, SSL, бэкапы — см. `IMPLEMENTATION_PLAN.md` (Фаза 0).
- **Mailcow** — почта подключается штатным Email Account (IMAP/SMTP) в Frappe, не требует кода этого app.
- **WhatsApp Business** — Фаза 7.
