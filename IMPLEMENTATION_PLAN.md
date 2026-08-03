# План реализации — Frappe CRM для logtex

> Заказ Kwork #63535668 · Бюджет 60 000 ₽ · Исполнитель: malenkisvetok (Азам, @FRNpwr)
> Основано на `TZ_Frappe_CRM (2).docx` и переписке.

---

## Статус реализации

Кастомное приложение **`logtex_crm/`** уже собрано в этом репозитории (код Фаз 1, 3, 4, 5, 6).
Инструкция по установке и настройке — в [`logtex_crm/README.md`](logtex_crm/README.md).
Осталось: развернуть на VPS (Фаза 0), подключить Mailcow (Фаза 2), боевые ключи Zadarma/Retell,
опционально WhatsApp (Фаза 7). Готовность полей Frappe CRM сверить при первом деплое.

---

## 1. Что делаем (scope в одном абзаце)

Разворачиваем **Frappe CRM** (self-hosted, на VPS) и кастомизируем под B2B/DTC-бизнес заказчика:
ведение базы (Компании / Контакты / Лиды / Сделки), роли и разграничение доступа,
почта через **Mailcow**, телефония через **Zadarma** (Asterisk — опционально),
голосовые AI-боты **Retell AI** (входящие через IVR + исходящие обзвоны из CRM),
сущность **Quote Request**, и — по возможности — **WhatsApp Business**.

Ключевая инженерная часть — **middleware-слой** (кастомное Frappe-приложение), который связывает
Zadarma ↔ Retell ↔ Frappe через webhooks и REST API.

---

## 2. Архитектура решения

```
                        ┌─────────────────────────────────────────┐
   Входящий звонок  →   │  Zadarma ATC  (+48 PL, +1 US)            │
                        │  IVR → маршрутизация на Retell-агента    │
                        └───────────────┬─────────────────────────┘
                                        │ webhook NOTIFY_END / recording
                                        ▼
   ┌──────────────┐   post-call   ┌───────────────────────────────┐   REST API
   │  Retell AI   │──webhook──────▶│   MIDDLEWARE                  │──────────────┐
   │  (боты)      │◀──Batch Call──│   кастомное Frappe-app        │              │
   └──────────────┘   API (out)    │   logtex_crm:                 │              ▼
                                   │   • whitelisted endpoints     │      ┌────────────────┐
   ┌──────────────┐   IMAP/SMTP    │   • matching по телефону      │      │  Frappe CRM     │
   │  Mailcow     │◀──────────────▶│   • маппинг полей             │◀────▶│  Lead / Deal /  │
   │  (почта)     │                │   • нотификации (ToDo)        │      │  Contact / Org /│
   └──────────────┘                └───────────────────────────────┘      │  Call Log / ... │
                                                                          └────────────────┘
   ┌──────────────┐   Cloud API (опц., фаза 7)                                    ▲
   │  WhatsApp Biz │───────────────────────────────────────────────────────────────┘
   └──────────────┘
```

**Принцип:** всё, что можно, делаем нативными средствами Frappe (Custom Fields, DocTypes, права,
статусы). Логику интеграций держим в **одном версионируемом кастомном приложении**, а не в разрозненных
Server Scripts из UI — так проще поддерживать и переносить (заказчик отдельно просил поддержку/доработки).

---

## 3. Технологический подход

| Решение | Выбор | Почему |
|---|---|---|
| Основа | Frappe Framework v15 + `frappe/crm` | по ТЗ |
| Кастомизация | Отдельное app `logtex_crm` | версионирование, fixtures, повторяемый деплой |
| Кастомные поля | Custom Field (fixtures в app) | переносимо между dev/prod |
| Middleware | `@frappe.whitelist()` endpoints в app | self-hosted → есть доступ к серверу (приоритет по ТЗ) |
| Fallback middleware | Cloudflare Worker | если понадобится вынести webhooks наружу |
| Веб-сервер | Nginx + Let's Encrypt (SSL) | webhooks требуют публичный HTTPS |
| Процессы | supervisor / systemd + Redis + MariaDB | стандарт Frappe bench |

---

## 4. Открытые вопросы к заказчику (закрыть ДО старта разработки)

Эти пункты в ТЗ помечены как вопросы или влияют на архитектуру:

1. **Пайплайны.** В Frappe CRM один глобальный набор статусов сделок. В ТЗ — 4 разных пайплайна
   (Sales, Sourcing/Procurement, Alpha DTC, Strategic Sourcing). Нужно согласовать способ реализации
   (см. раздел 8). 4-й пайплайн («Strategic Sourcing») — стадии не определены, нужны от заказчика.
2. **Две АТС одновременно?** ТЗ спрашивает, можно ли подключить Zadarma И Asterisk сразу.
   Рекомендация: оставить **только Zadarma** (номера уже на ней, IVR→Retell уже настроен). Asterisk — не подключать, если нет явной причины. Подтвердить.
3. **Транскрипты разговоров** — как хранить: отдельное поле (Long Text) в Call Log, вложение-файл,
   или и то и то. Рекомендация: текст в поле + оригинал ссылкой. Подтвердить.
4. **Country** — грузить полный список стран? Ответ: да, в Frappe есть встроенный DocType `Country`
   с полным списком — используем **Link → Country** вместо ручного Select. Подтвердить.
5. **WhatsApp Business** — в ТЗ «желательно». Уточнить: входит в текущий бюджет 60к или как отдельная
   фаза/доплата. Нужен доступ к Meta WhatsApp Cloud API (верифицированный бизнес-аккаунт).
6. **VPS и доступы** — заказчик должен предоставить: VPS (спеки — раздел 5), домен, и доступы/ключи:
   Zadarma (API key+secret), Retell (API key, agent IDs), Mailcow (или создать), Meta (для WhatsApp).
7. **Объём звонков** — сколько звонков/день ожидается (влияет на нагрузку и Batch-лимиты Retell).

---

## 5. Инфраструктура / VPS (ответ на вопрос заказчика из чата)

Заказчик спросил «какие данные для VPS, сколько CPU/ядер». Рекомендация:

**Вариант А (рекомендуемый) — 2 сервера:**
- **VPS-1 (CRM + middleware):** 4 vCPU / 8 GB RAM / 80–120 GB SSD NVMe, Ubuntu 22.04 LTS.
- **VPS-2 (Mailcow):** 2–4 vCPU / 6–8 GB RAM / 60+ GB SSD (Mailcow требует ≥6 GB и портит соседей по ресурсам; свой PTR/rDNS для доставляемости почты).

**Вариант Б (бюджетный) — 1 сервер:** 6 vCPU / 12–16 GB RAM / 160 GB SSD — CRM и Mailcow вместе
(допустимо на старте, но почтовый сервер на одном хосте с CRM — компромисс по надёжности).

Обязательно: **домен + SSL** (Let's Encrypt), т.к. webhooks Zadarma/Retell работают только по HTTPS.
Публичные поддомены, напр.: `crm.<domain>`, `mail.<domain>`.

---

## 6. Поэтапный план (фазы, задачи, результат)

### Фаза 0 — Подготовка и окружение (1–2 дня)
- [ ] Закрыть открытые вопросы из раздела 4, получить доступы/ключи.
- [ ] Провижининг VPS, домен, DNS, SSL.
- [ ] Установка `frappe-bench`, Frappe v15, приложения `frappe/crm`, создание сайта.
- [ ] Настройка Nginx + Let's Encrypt, supervisor, бэкапы (ежедневный `bench backup` + off-site).
- [ ] Создать каркас кастомного app `logtex_crm` (`bench new-app`), подключить к сайту.
- **Результат:** рабочая CRM по HTTPS-домену, пустое кастомное app в git.

### Фаза 1 — Модель данных, роли, пайплайны (2–3 дня)
- [ ] Кастомные поля на Organization / Contact / Lead / Deal (раздел 7), выгрузить в fixtures.
- [ ] Поле **Project** (Amwals/Alpha/NG/LUX) на Lead, Deal, Contact, Organization, Note, Task, Call Log.
- [ ] Настроить статусы под пайплайны (раздел 8).
- [ ] Роли и права: стандартное разграничение + (опц.) ограничение по Project через User Permissions.
- [ ] Настроить side-panel layout Frappe CRM, чтобы новые поля отображались в UI.
- **Результат:** карточки Lead/Deal/Contact/Org с нужными полями, работающий kanban по пайплайнам.

### Фаза 2 — Почта (Mailcow) (1 день)
- [ ] Развернуть/подключить Mailcow, создать ящики.
- [ ] В Frappe завести Email Account (IMAP+SMTP) на ящики Mailcow, включить входящую/исходящую синхр.
- [ ] Проверить, что переписка привязывается к Lead/Deal/Contact (Communication) и видна в CRM.
- **Результат:** двусторонняя переписка внутри CRM.

### Фаза 3 — Телефония Zadarma (3–5 дней)
- [ ] Endpoint `logtex_crm.api.zadarma.webhook` (проверка подписи Zadarma).
- [ ] Обработка событий Zadarma (NOTIFY_START/ANSWER/END/RECORD) → создание/обновление **CRM Call Log**.
- [ ] **Матчинг по номеру:** найден контакт → привязать звонок к Lead/Deal/Contact; не найден → создать Lead.
- [ ] Обязательные поля при автосоздании: Телефон, Source, **Project по маппингу номера** (+48→HABA-линия, +1→US-линия), дата/время.
- [ ] Прикрепление **записи разговора** (recording URL) к Call Log.
- [ ] Click-to-call из CRM (кнопка «Позвонить» → Zadarma callback API).
- [ ] Автообновление поля **Last Contact Date** при звонке.
- **Результат:** звонки Zadarma автоматически попадают в CRM с записями и привязкой.

### Фаза 4 — Retell AI: входящие / post-call (3–5 дней)
- [ ] Endpoint `logtex_crm.api.retell.post_call` (проверка подписи Retell).
- [ ] **Сценарий 1 (новый номер):** записать все поля из webhook как есть (caller_name, company_name,
      contact_email, phone, call_purpose_summary, interest_level, counterparty_role→Type,
      lead_source_tag→Campaign Source, call_outcome, Retell Call/Agent ID).
- [ ] **Сценарий 2 (существующий контакт):** НЕ трогаем канонические поля; пишем в «Bot Suggested …»
      (Company/Email/Mobile/Contact Name/Call Summary) + **Bot Review Status = Не проверено**.
- [ ] **Нотификация ответственному менеджеру** (ToDo + уведомление) при новом предложении бота.
- [ ] Транскрипт → в Call Log (по решению из вопроса №3).
- [ ] Защита от порчи данных ботом (ограничения перезаписи — суть Сценария 2).
- **Результат:** боты обогащают CRM без риска затереть верные данные; менеджер ревьюит.

### Фаза 5 — Retell AI: исходящие обзвоны из CRM (2–3 дня)
- [ ] Custom DocType **Call Campaign** (список номеров/лидов, агент, статус).
- [ ] Кнопка **«Запустить»** → Retell Batch Call API (`POST /v2/create-batch-call`).
- [ ] Обратная синхронизация статусов кампании через webhook.
- **Результат:** менеджер запускает обзвон по списку прямо из CRM, видит статусы.

### Фаза 6 — Quote Request (1–2 дня)
- [ ] Lightweight DocType **Quote Request** (Product Inquiry): связь с Contact/Organization,
      Requested Product (Link→Product Category), Status (Новый/Quote отправлен/Конвертирован/Отклонён),
      Source Call (Link→Call Log), Notes.
- [ ] Логика: явный запрос товара от существующего клиента → создать Quote Request «Новый запрос»
      + нотификация менеджеру (тот же механизм).
- [ ] Ручная конвертация Quote Request → Deal (в Sales Pipeline, стадия «Quote/Sample Sent»).
- **Результат:** входящие товарные запросы не теряются и управляемо превращаются в сделки.

### Фаза 7 — WhatsApp Business (опционально, 2–3 дня)
- [ ] Интеграция через Meta WhatsApp Cloud API (frappe_whatsapp или кастом), приём/отправка в карточке.
- **Результат:** переписка WhatsApp в CRM. *(Подтвердить бюджет — раздел 4.5.)*

### Фаза 8 — Тестирование, обучение, сдача (2–3 дня)
- [ ] E2E-сценарии: входящий звонок→бот→лид; обзвон→кампания; запрос→Quote Request→Deal; почта; права.
- [ ] Резервное копирование, мониторинг, документация по эксплуатации.
- [ ] Обучение заказчика + передача доступов.
- **Результат:** приёмка по чеклисту (раздел 12).

---

## 7. Модель данных — кастомные поля (из ТЗ)

Поля на **Organization / Contact** (и, где указано, на Lead/Deal):

| Поле | Тип | Значения / примечание |
|---|---|---|
| Project | Select | Amwals, Alpha, NG, LUX (на Lead/Deal/Contact/Org/Note/Task/Call Log) |
| Type | Select | Supplier / Customer / Both / Service / Logistics / Partner / Competitor / B2C |
| Field | Select | Manufacturer / Distributor / Trader / Logistic / HoReCa / Co-Packer / Private Label / E-commerce / Certification Body / Retail |
| Selling/Buying Entity | Select | HABA / AMWALS |
| Country | Link → Country | полный список стран (встроенный) |
| Region | Select | Europe / North America / South America / Asia / Central Asia |
| State | Text | штат/область |
| Whatsapp | Text | |
| Mobile Phone | Text | |
| LinkedIn | Text | |
| Facebook | Text | |
| Product Category | Select/Link | Berries / Ingredients / Supplements |
| Status | Select | New Lead / Negotiating / Active / Inactive / Lost |
| Responsible Manager | Link → User | |
| Source | Select | Referral / Trade Show / Website / Cold Outreach / LinkedIn / Outbound AI Call |
| Attribution Source | Text | живёт на **Deal** |
| Last Contact Date | Date | авто-обновление при звонке/письме |
| Interest Level | Select | High / Middle / Low / Not relevant / Refusal |
| Interest | Text | краткое резюме потребностей |
| Notes | Text | |
| Campaign Source | Text | напр. `Serbia_call_07.07.26` — метрика волны обзвона |
| Call Outcome | Select | Hot Request / Lead captured / Info-only / Contact declined / Callback requested / Not relevant |
| Retell Call ID | Data | |
| Retell Agent ID | Data | |

**Поля для Сценария 2 (только бот):** Bot Suggested Company, Bot Suggested Email, Bot Suggested Mobile,
Bot Suggested Contact Name, Bot Call Summary, **Bot Review Status** (Не проверено / Подтверждено / Отклонено).

---

## 8. Пайплайны — как реализуем (требует согласования)

Ограничение: у Frappe CRM один общий набор `CRM Deal Status`. Варианты:

- **Вариант 1 (рекомендуемый):** поле **Pipeline** (Select) + суперсет статусов; kanban фильтруется по
  Pipeline/Project. Быстро, нативно, но пользователь видит все статусы в общем списке.
- **Вариант 2:** кастомная логика/представления, разделяющие статусы по Pipeline (больше кода).
- **Вариант 3:** отдельные представления (saved filters) на Project — минимальный вариант.

Пайплайны из ТЗ:
1. **Sales (AMWALS):** New Lead → Qualified → Quote/Sample Sent → Negotiation → Contract Signed → Won · параллельно **Lost** (+ «Причина потери»).
2. **Sourcing/Procurement (AMWALS):** Initial Contact → Quote/Sample Requested → Quote/Sample Received → Price Negotiation → Contract Signed → Active Supplier · параллельно **Rejected** (+ причина).
3. **Alpha (DTC):** Lead Captured → Email/Content Nurturing → Add to Cart/Checkout Started → First Purchase → Repeat Customer · параллельно **Churned/Inactive** (+ стадия отвала).
4. **Strategic Sourcing Services:** ⚠️ стадии не определены — запросить у заказчика.

---

## 9. Интеграции — технические детали

**Zadarma:** REST API + webhooks; события NOTIFY_START/INTERNAL/ANSWER/END/RECORD. Маппинг номер→Project
(+48→HABA, +1→US). Записи — по recording URL. Click-to-call — метод callback API. Проверка подписи запросов.

**Retell AI:** post-call webhook (post-call data → поля CRM); исходящие — Batch Call API
(`POST /v2/create-batch-call`); статусы — обратный webhook. Хранить Retell Call ID / Agent ID для связи.

**Mailcow:** стандартный IMAP/SMTP → Frappe Email Account. Важно: rDNS/SPF/DKIM/DMARC для доставляемости.

**Middleware (`logtex_crm`):** endpoints `@frappe.whitelist(allow_guest=True)` для webhooks с верификацией
подписи; вся бизнес-логика матчинга/маппинга/нотификаций — здесь. Fallback — Cloudflare Worker.

---

## 10. Риски и на что заложиться

| Риск | Митигация |
|---|---|
| Бот затирает верные данные клиента | Сценарий 2: shadow-поля «Bot Suggested» + ручной ревью (уже в ТЗ) |
| 4 разных пайплайна в одной CRM | Согласовать Вариант 1/2/3 (раздел 8) до разработки |
| Доставляемость почты Mailcow | Отдельный VPS, корректные PTR/SPF/DKIM/DMARC |
| Webhooks требуют публичный HTTPS | Домен + SSL с Фазы 0 |
| Объём/лимиты Retell Batch Call | Уточнить объёмы, добавить очередь/throttling |
| Дубли Lead при звонках | Идемпотентность по Retell Call ID + матчинг по нормализованному номеру |
| **Объём > бюджета/срока** | Полный scope ≈ 3–4 недели, а не «неделя»; резать по фазам (см. ниже) |

---

## 11. Оценка сроков (реалистично)

Суммарно **≈ 3–4 недели** фокусной работы одного опытного Frappe-разработчика (изначальная оценка
«неделя» нереалистична — сам исполнитель отметил, что ТЗ сложнее ожидаемого).

**Приоритизация под бюджет 60к (если резать):**
- **MVP (must have):** Фазы 0–4 — CRM, поля, почта, телефония Zadarma, Retell входящие. Это ядро ценности.
- **Фаза 2 (следующий этап):** Фазы 5–6 — исходящие обзвоны, Quote Request.
- **Опция/доплата:** Фаза 7 — WhatsApp.

Рекомендую зафиксировать с заказчиком, что входит в 60к, а что — в поддержку/доработки (он сам просил
про дальнейшую поддержку — это хорошая рамка для деления на этапы).

---

## 12. Чеклист приёмки

- [ ] CRM доступна по HTTPS, бэкапы настроены.
- [ ] Все кастомные поля на месте и видны в UI; сегментация по Project работает.
- [ ] Роли/права разграничены.
- [ ] Почта Mailcow: входящие/исходящие видны в карточках.
- [ ] Входящий звонок Zadarma → Call Log с записью + привязка/создание Lead + Project по номеру.
- [ ] Retell post-call: Сценарий 1 и 2 работают; уведомление менеджеру приходит.
- [ ] Исходящая кампания запускается из CRM, статусы синхронизируются.
- [ ] Quote Request создаётся, уведомляет, конвертируется в Deal.
- [ ] (Опц.) WhatsApp переписка в CRM.
- [ ] Заказчик обучён, доступы переданы, документация есть.
