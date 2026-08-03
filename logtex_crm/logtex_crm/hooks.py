app_name = "logtex_crm"
app_title = "Logtex CRM"
app_publisher = "logtex"
app_description = "Кастомизация и интеграции Frappe CRM для logtex (Zadarma, Retell AI, Mailcow, WhatsApp)."
app_email = "admin@logtex.local"
app_license = "MIT"
# Имя установленного приложения Frappe CRM в bench — "crm".
required_apps = ["crm"]

# ------------------------------------------------------------------------------
# Установка / миграции
# ------------------------------------------------------------------------------
# Кастомные поля, статусы пайплайнов и дефолтные записи создаются идемпотентно
# и на install, и на каждую миграцию — так схема на dev и prod всегда совпадает.
after_install = "logtex_crm.setup.install.after_install"
after_migrate = "logtex_crm.setup.install.after_migrate"

# ------------------------------------------------------------------------------
# Document Events (серверная логика на канонических DocType Frappe CRM)
# ------------------------------------------------------------------------------
doc_events = {
    "CRM Call Log": {
        # Обновляем "Last Contact Date" на связанной карточке при появлении звонка.
        "after_insert": "logtex_crm.api.utils.on_call_log_after_insert",
        "on_update": "logtex_crm.api.utils.on_call_log_after_insert",
    },
    # Предупреждение о дублях (название организации / телефон / email).
    "CRM Organization": {
        # повтор названия не роняет импорт: запись получает имя «Название (2)»
        # и пометку «возможный дубль»
        "before_insert": "logtex_crm.api.dedupe.ensure_unique_org_name",
        "validate": [
            # проект в организацию подтягивается из лида (для конвертации Lead→Deal)
            "logtex_crm.api.dedupe.inherit_project_org",
            "logtex_crm.api.dedupe.validate_duplicates",
        ],
    },
    "CRM Lead": {
        "validate": "logtex_crm.api.dedupe.validate_duplicates",
    },
    "CRM Deal": {
        # При конвертации Lead→Deal переносим на сделку звонки и заметки лида.
        "after_insert": "logtex_crm.api.utils.on_deal_after_insert",
    },
    "Communication": {
        # Входящее письмо привязываем к карточке по адресу отправителя.
        "after_insert": "logtex_crm.api.email_link.link_incoming_email",
    },
    # Заказчик правит поле Pipeline у статуса — form-script пересобирается сам.
    "CRM Deal Status": {
        "after_insert": "logtex_crm.setup.pipeline_ui.regenerate",
        "on_update": "logtex_crm.setup.pipeline_ui.regenerate",
        "on_trash": "logtex_crm.setup.pipeline_ui.regenerate",
    },
    "CRM Lead Status": {
        "after_insert": "logtex_crm.setup.pipeline_ui.regenerate",
        "on_update": "logtex_crm.setup.pipeline_ui.regenerate",
        "on_trash": "logtex_crm.setup.pipeline_ui.regenerate",
    },
    "Quote Request": {
        # список запросов на карточке компании/контакта обновляется сам
        "after_insert": "logtex_crm.api.quote_summary.on_quote_change",
        "on_update": "logtex_crm.api.quote_summary.on_quote_change",
        "on_trash": "logtex_crm.api.quote_summary.on_quote_change",
    },
    "Contact": {
        "before_insert": [
            # служебные адреса (postmaster@, mailer-daemon@) не заводим как контакты
            "logtex_crm.api.dedupe.block_system_contacts",
        ],
        # email/телефон из плоских колонок импорта переносим в дочерние таблицы
        # ДО того, как контроллер пересчитает первичные значения
        "before_validate": "logtex_crm.api.dedupe.sync_contact_channels",
        "validate": [
            # проект в контакт подтягивается из организации (если не задан)
            "logtex_crm.api.dedupe.inherit_project",
            "logtex_crm.api.dedupe.validate_duplicates",
        ],
    },
}

# ------------------------------------------------------------------------------
# Кнопки на чужих доктайпах (CRM Organization живёт в приложении crm)
# ------------------------------------------------------------------------------
doctype_js = {
    "CRM Organization": "public/js/crm_organization.js",
}
doctype_list_js = {
    "CRM Organization": "public/js/crm_organization_list.js",
}

# ------------------------------------------------------------------------------
# Связанные документы на карточках (раздел Connections)
# ------------------------------------------------------------------------------
# Без этого Quote Request не видно с карточки компании/контакта — связь есть
# в данных, но в интерфейсе её нет.
override_doctype_dashboards = {
    "CRM Organization": "logtex_crm.api.dashboards.organization_dashboard",
    "Contact": "logtex_crm.api.dashboards.contact_dashboard",
}

# ------------------------------------------------------------------------------
# Fixtures (переносимая конфигурация; кастомные поля создаём кодом, а не тут)
# ------------------------------------------------------------------------------
# Пайплайн-статусы и Property Setters создаются в setup/install.py.
# Здесь оставляем только то, что удобно версионировать как данные при желании.
fixtures = []

# ------------------------------------------------------------------------------
# Scheduled Tasks
# ------------------------------------------------------------------------------
scheduler_events = {
    "cron": {
        # Подстраховка: подтягиваем статусы исходящих кампаний, если webhook потерялся.
        "*/10 * * * *": [
            "logtex_crm.api.retell.reconcile_running_campaigns",
        ],
        # Если почтовый сервер банил наш IP и приём был поставлен на паузу —
        # сами включим приём обратно, как только сервер снова доступен.
        "*/20 * * * *": [
            "logtex_crm.setup.mail_guard.auto_recover",
        ],
    },
}

# ------------------------------------------------------------------------------
# Логирование чувствительных webhook-эндпоинтов
# ------------------------------------------------------------------------------
# allow_guest-методы объявлены прямо в api/*.py через @frappe.whitelist(allow_guest=True).
