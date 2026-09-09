# Развёртывание — logtex CRM (production)

Дата: 2026-07-15 · Статус: **развёрнуто, домен + HTTPS активны**

## Сервер
| | |
|---|---|
| Домен | **https://onboard.nexosz.com** |
| IP | `185.162.251.249` |
| Хостнейм провайдера | `v2202607375882477561.goodsrv.de` |
| ОС | Ubuntu 24.04.4 LTS |
| Ресурсы | 4 vCPU / 8 GB RAM / 240 GB SSD (+2 GB swap) |
| Сайт Frappe (bench) | `onboard.nexosz.com` (dns_multitenant on) |

## Доступ (SSH — только по ключу)
```bash
ssh logtex-vps            # алиас в ~/.ssh/config, ключ ~/.ssh/logtex_vps
```
Пароль-логин по SSH отключён. Приватный ключ `~/.ssh/logtex_vps` — единственный способ входа, не потерять.

## CRM
| | |
|---|---|
| URL | **https://onboard.nexosz.com/** (→ `/crm`) |
| Desk (админка) | https://onboard.nexosz.com/app |
| Логин | `Administrator` |
| Пароль | см. `/root/logtex_provision.env` на сервере (в репозиторий не выносится) |

SSL: Let's Encrypt, автопродление (`certbot.timer` active) с reload nginx. HTTP → 301 на HTTPS.

## Что установлено
- Frappe **v15.114** (production: nginx + supervisor + 2×redis + gunicorn + 2 воркера + scheduler)
- Frappe CRM **1.78** (`main`)
- **logtex_crm 0.1.0** — наше приложение (кастомные поля, 5 DocType, 4 пайплайна, middleware Zadarma/Retell)
- MariaDB 10.11 (utf8mb4). Пароль root БД — в `/root/logtex_provision.env` (только root).

## Webhook-адреса (вписать в ЛК Zadarma / Retell)
- **Zadarma:** `https://onboard.nexosz.com/api/method/logtex_crm.api.zadarma.webhook`
- **Retell:**  `https://onboard.nexosz.com/api/method/logtex_crm.api.retell.post_call`

## Проверено
- HTTPS снаружи — 200, сертификат валиден; http→https редирект.
- Логин Administrator, `/crm`, `/app` — работают.
- 37 кастомных полей на CRM Lead, `project` на 7 DocType, 29 стадий пайплайнов, оба webhook-эндпоинта отвечают.
- Демо: лид `CRM-LEAD-2026-00001`, кампания `CAMP-2026-00001`.
- Все 6 сервисов supervisor — RUNNING.

## Что осталось (нужны доступы заказчика)
1. **Ключи** в CRM → **Logtex CRM Settings**: Zadarma (key+secret), Retell (API key, agent IDs), маппинг номер→Project.
2. Прописать webhook-URL (см. выше) в ЛК Zadarma и Retell.
3. **Mailcow** — подключить ящики как Email Account (IMAP/SMTP).
4. Реальные тесты (звонок→лид, обзвон, post-call автозаполнение).
5. Стадии пайплайна **Strategic Sourcing** (в ТЗ не заданы).
6. WhatsApp Business — по решению (фаза 2).

## Обновление кода на проде

Приложение на сервере — обычный клон этого репозитория (`main` отслеживает `origin/main`),
поэтому выкладка это:

```bash
ssh logtex-vps
cd /home/frappe/frappe-bench/apps/logtex_crm
sudo -u frappe git pull
sudo supervisorctl restart all          # нужен, если менялся python-код
```

Если менялись DocType или кастомные поля — дополнительно
`sudo -u frappe bench --site onboard.nexosz.com migrate`.

Проверка после выкладки:

```bash
cd /home/frappe/frappe-bench
sudo -u frappe bench --site onboard.nexosz.com execute logtex_crm.tests.e2e.run
sudo -u frappe bench --site onboard.nexosz.com execute logtex_crm.tests.live.check
```

**Правки вносить только через репозиторий.** Раньше файлы копировали на сервер руками, из-за чего
прод разъезжался с git: в рабочем дереве лежало 33 файла вне репозитория, а в `setup/email_setup.py`
хранились пароли от почтовых ящиков открытым текстом. Сейчас пароли лежат в
`mail_accounts.local.json` (права 600, в `.gitignore`) — этот файл в репозиторий не попадает
и при переустановке его нужно положить рядом заново, образец — `mail_accounts.example.json`.

---

## Переустановка с нуля
`deploy/provision.sh` (идемпотентный) воспроизводит стек на чистом Ubuntu 24.04.
Скрипты домена/SSL: `rename_domain.sh`, `ssl_setup.sh` (в рабочих заметках).
