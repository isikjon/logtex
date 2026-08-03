# -*- coding: utf-8 -*-
"""
Определения кастомных полей для Frappe CRM согласно ТЗ.

Поля создаются программно через frappe.custom.doctype.custom_field.custom_field.create_custom_fields
(вызывается из setup/install.py на after_install и after_migrate). Это переносимо между dev/prod
и не требует ручных fixtures-JSON.

ВАЖНО про имена полей:
  Имена подобраны так, чтобы не конфликтовать со стандартными полями Frappe CRM
  (например TZ "Type" -> counterparty_type, TZ "Status" -> account_status,
   TZ "Source" -> lead_source_channel — т.к. status/source/type уже заняты стандартом).
  Если на конкретной версии CRM возникнет конфликт — достаточно поправить fieldname здесь.
"""

# --- Значения Select-полей (из ТЗ) ------------------------------------------------


def _sel(*values):
    """
    Список опций Select с ОБЯЗАТЕЛЬНОЙ пустой первой строкой.

    Без пустой опции Frappe автоматически подставляет первое значение, и поле
    невозможно оставить незаполненным (поймали на проде: всем лидам проставилось
    project=Amwals, type=Supplier, region=Europe).
    """
    return "\n".join(("",) + values)


PROJECT_OPTIONS = _sel("Amwals", "Alpha", "NG", "LUX")

TYPE_OPTIONS = _sel(
    "Supplier", "Customer", "Both", "Service", "Logistics", "Partner", "Competitor", "B2C",
)

FIELD_OPTIONS = _sel(
    "Manufacturer", "Distributor", "Trader", "Logistic", "HoReCa", "Co-Packer",
    "Private Label", "E-commerce", "Certification Body", "Retail",
)

ENTITY_OPTIONS = _sel("HABA", "AMWALS")

REGION_OPTIONS = _sel(
    "Europe", "North America", "South America", "Asia", "Central Asia",
)

PRODUCT_CATEGORY_OPTIONS = _sel("Berries", "Ingredients", "Supplements")

ACCOUNT_STATUS_OPTIONS = _sel(
    "New Lead", "Negotiating", "Active", "Inactive", "Lost",
)

SOURCE_OPTIONS = _sel(
    "Referral", "Trade Show", "Website", "Cold Outreach", "LinkedIn", "Outbound AI Call",
)

INTEREST_LEVEL_OPTIONS = _sel(
    "High", "Middle", "Low", "Not relevant", "Refusal",
)

CALL_OUTCOME_OPTIONS = _sel(
    "Hot Request", "Lead captured", "Info-only", "Contact declined",
    "Callback requested", "Not relevant",
)

BOT_REVIEW_STATUS_OPTIONS = _sel(
    "Не проверено", "Подтверждено", "Отклонено",
)

# Наборы стадий для пайплайнов (для Select-поля pipeline на карточке).
PIPELINE_OPTIONS = _sel(
    "Sales (AMWALS)",
    "Sourcing / Procurement (AMWALS)",
    "Alpha (DTC)",
    "Strategic Sourcing Services",
)


# --- Переиспользуемые блоки полей -------------------------------------------------

def _project_field(insert_after="naming_series", reqd=0):
    """
    Поле Project — сегментация. Ставится на множество DocType.

    reqd=1 только для точек РУЧНОГО ввода (Lead, Organization). На Deal/Contact
    не делаем обязательным: они автосоздаются при конвертации лида и mandatory
    сломал бы кнопку «Convert». Автоматика (боты) вставляет с ignore_mandatory,
    поэтому обязательность на неё не влияет.
    """
    return {
        "fieldname": "project",
        "label": "Project",
        "fieldtype": "Select",
        "options": PROJECT_OPTIONS,
        "insert_after": insert_after,
        "in_standard_filter": 1,
        "in_list_view": 1,
        "translatable": 0,
        "reqd": reqd,
    }


def _party_profile_fields():
    """
    Общий блок «профиля контрагента» из ТЗ.
    Применяется к CRM Lead, CRM Deal, CRM Organization, Contact.
    """
    return [
        # Якорь custom_nexosz_project — Link-поле проекта, заведённое заказчиком.
        {"fieldname": "logtex_profile_sb", "label": "Profile",
         "fieldtype": "Section Break", "insert_after": "custom_nexosz_project",
         "collapsible": 1},

        {"fieldname": "counterparty_type", "label": "Type", "fieldtype": "Select",
         "options": TYPE_OPTIONS, "insert_after": "logtex_profile_sb", "in_standard_filter": 1},
        {"fieldname": "business_field", "label": "Field", "fieldtype": "Select",
         "options": FIELD_OPTIONS, "insert_after": "counterparty_type"},
        {"fieldname": "selling_buying_entity", "label": "Selling/Buying Entity",
         "fieldtype": "Select", "options": ENTITY_OPTIONS, "insert_after": "business_field"},
        {"fieldname": "product_category", "label": "Product Category", "fieldtype": "Select",
         "options": PRODUCT_CATEGORY_OPTIONS, "insert_after": "selling_buying_entity"},
        {"fieldname": "account_status", "label": "Status", "fieldtype": "Select",
         "options": ACCOUNT_STATUS_OPTIONS, "insert_after": "product_category",
         "in_standard_filter": 1},
        {"fieldname": "lead_source_channel", "label": "Source", "fieldtype": "Select",
         "options": SOURCE_OPTIONS, "insert_after": "account_status", "in_standard_filter": 1},

        {"fieldname": "logtex_profile_cb1", "label": "", "fieldtype": "Column Break",
         "insert_after": "lead_source_channel"},

        {"fieldname": "responsible_manager", "label": "Responsible Manager",
         "fieldtype": "Link", "options": "User", "insert_after": "logtex_profile_cb1",
         "in_standard_filter": 1},
        {"fieldname": "interest_level", "label": "Interest Level", "fieldtype": "Select",
         "options": INTEREST_LEVEL_OPTIONS, "insert_after": "responsible_manager",
         "in_standard_filter": 1},
        {"fieldname": "interest_summary", "label": "Interest", "fieldtype": "Small Text",
         "insert_after": "interest_level",
         "description": "Краткое резюме о потребностях клиента"},
        {"fieldname": "last_contact_date", "label": "Last Contact Date", "fieldtype": "Date",
         "insert_after": "interest_summary", "read_only": 1,
         "description": "Авто-обновление при звонке/письме"},
        {"fieldname": "client_notes", "label": "Notes", "fieldtype": "Small Text",
         "insert_after": "last_contact_date"},

        # --- Гео / соцсети ---
        {"fieldname": "logtex_geo_sb", "label": "Geo & Contacts",
         "fieldtype": "Section Break", "insert_after": "client_notes", "collapsible": 1},

        {"fieldname": "country", "label": "Country", "fieldtype": "Link", "options": "Country",
         "insert_after": "logtex_geo_sb", "in_standard_filter": 1},
        {"fieldname": "region", "label": "Region", "fieldtype": "Select", "options": REGION_OPTIONS,
         "insert_after": "country", "in_standard_filter": 1},
        {"fieldname": "state", "label": "State", "fieldtype": "Data", "insert_after": "region",
         "description": "Штат / Область"},
        {"fieldname": "mobile_phone", "label": "Mobile Phone", "fieldtype": "Data",
         "options": "Phone", "insert_after": "state"},
        {"fieldname": "whatsapp_no", "label": "Whatsapp", "fieldtype": "Data", "options": "Phone",
         "insert_after": "mobile_phone"},

        {"fieldname": "logtex_geo_cb1", "label": "", "fieldtype": "Column Break",
         "insert_after": "whatsapp_no"},

        {"fieldname": "linkedin", "label": "LinkedIn", "fieldtype": "Data",
         "insert_after": "logtex_geo_cb1"},
        {"fieldname": "facebook", "label": "Facebook", "fieldtype": "Data",
         "insert_after": "linkedin"},
        {"fieldname": "campaign_source", "label": "Campaign Source", "fieldtype": "Data",
         "insert_after": "facebook",
         "description": "Метрика конкретной волны обзвона, напр. Serbia_call_07.07.26"},
        {"fieldname": "call_outcome", "label": "Call Outcome", "fieldtype": "Select",
         "options": CALL_OUTCOME_OPTIONS, "insert_after": "campaign_source"},
    ]


def _retell_id_fields(insert_after):
    """Служебные ID Retell — для связи звонка и записи."""
    return [
        {"fieldname": "retell_call_id", "label": "Retell Call ID", "fieldtype": "Data",
         "insert_after": insert_after, "read_only": 1, "no_copy": 1, "unique": 0},
        {"fieldname": "retell_agent_id", "label": "Retell Agent ID", "fieldtype": "Data",
         "insert_after": "retell_call_id", "read_only": 1, "no_copy": 1},
    ]


def _bot_suggested_fields(insert_after):
    """
    Сценарий 2 (ТЗ п.4.3): для СУЩЕСТВУЮЩЕГО контакта бот НЕ трогает канонические поля,
    а пишет в теневые «Bot Suggested». Менеджер ревьюит. Так исключаем порчу данных.
    """
    return [
        {"fieldname": "bot_review_sb", "label": "Bot Data (for review)",
         "fieldtype": "Section Break", "insert_after": insert_after, "collapsible": 1},

        {"fieldname": "bot_review_status", "label": "Bot Review Status", "fieldtype": "Select",
         "options": BOT_REVIEW_STATUS_OPTIONS, "insert_after": "bot_review_sb",
         "in_standard_filter": 1},
        {"fieldname": "bot_suggested_contact_name", "label": "Bot Suggested Contact Name",
         "fieldtype": "Data", "insert_after": "bot_review_status", "read_only": 1},
        {"fieldname": "bot_suggested_company", "label": "Bot Suggested Company",
         "fieldtype": "Data", "insert_after": "bot_suggested_contact_name", "read_only": 1},
        {"fieldname": "bot_suggested_email", "label": "Bot Suggested Email",
         "fieldtype": "Data", "options": "Email", "insert_after": "bot_suggested_company",
         "read_only": 1},
        {"fieldname": "bot_suggested_mobile", "label": "Bot Suggested Mobile",
         "fieldtype": "Data", "insert_after": "bot_suggested_email", "read_only": 1},

        {"fieldname": "bot_review_cb1", "label": "", "fieldtype": "Column Break",
         "insert_after": "bot_suggested_mobile"},

        {"fieldname": "bot_call_summary", "label": "Bot Call Summary", "fieldtype": "Long Text",
         "insert_after": "bot_review_cb1", "read_only": 1},
        # Полная расшифровка последнего разговора прямо в карточке — чтобы не искать
        # её по звонкам (запрос заказчика: «вынести эти два поля в карточку»).
        {"fieldname": "bot_call_transcript", "label": "Bot Call Transcript",
         "fieldtype": "Long Text", "insert_after": "bot_call_summary", "read_only": 1},

        # История ВСЕХ предложений бота. Поля выше показывают последний звонок,
        # а здесь сохраняется каждый: повторный звонок больше не затирает
        # непроверенные данные предыдущего.
        {"fieldname": "bot_suggestions", "label": "Bot Suggestions (history)",
         "fieldtype": "Table", "options": "Bot Suggestion",
         "insert_after": "bot_call_transcript",
         "description": "Каждый звонок отдельной строкой. Ничего не перезаписывается."},
    ] + _retell_id_fields("bot_suggestions")


def _original_number_field(insert_after):
    """Номер, по которому реально звонили.

    При холодном обзвоне имя лида сначала равно номеру, а после разговора бот
    заменяет его на имя человека — и понять, куда звонили, становится нельзя.
    Здесь номер сохраняется навсегда.
    """
    return [{
        "fieldname": "original_number", "label": "Dialed Number", "fieldtype": "Data",
        "insert_after": insert_after, "read_only": 1, "in_standard_filter": 1,
        "description": "Номер, на который был совершён первый звонок",
    }]


def _quote_summary_field(insert_after):
    """Список запросов Quote Request прямо на карточке (заполняется автоматически)."""
    return [{
        "fieldname": "quote_requests_summary", "label": "Quote Requests",
        "fieldtype": "Text Editor", "insert_after": insert_after, "read_only": 1,
        "description": "Запросы на товар по этой карточке. Обновляется автоматически.",
    }]


def _duplicate_fields(insert_after):
    """
    Пометка возможного дубля. Импорт НИКОГДА не должен падать из-за повтора:
    строка загружается, а карточка помечается как возможный дубль, чтобы менеджер
    потом объединил её с основной (см. отчёт Duplicate Organizations).
    """
    return [
        {"fieldname": "is_possible_duplicate", "label": "Possible Duplicate",
         "fieldtype": "Check", "insert_after": insert_after, "in_standard_filter": 1,
         "description": "Set automatically: name, phone, website or email matched"},
        {"fieldname": "duplicate_of", "label": "Duplicate Of", "fieldtype": "Data",
         "insert_after": "is_possible_duplicate", "read_only": 1,
         "description": "Primary record to merge with"},
        {"fieldname": "duplicate_reason", "label": "Duplicate Reason", "fieldtype": "Small Text",
         "insert_after": "duplicate_of", "read_only": 1},
    ]


def _pipeline_fields(insert_after):
    """Поле Pipeline + обязательная причина выхода (Lost / Rejected / Churned)."""
    return [
        {"fieldname": "pipeline", "label": "Pipeline", "fieldtype": "Select",
         "options": PIPELINE_OPTIONS, "insert_after": insert_after, "in_standard_filter": 1,
         "in_list_view": 1},
        {"fieldname": "pipeline_exit_reason", "label": "Exit Reason",
         "fieldtype": "Small Text", "insert_after": "pipeline",
         "description": "Обязательно при Lost / Rejected / Churned",
         "mandatory_depends_on": "eval:['Lost','Rejected','Churned','Inactive'].includes(doc.account_status)"},
    ]


# --- Сборка полной карты кастомных полей ------------------------------------------

def get_custom_fields():
    """Возвращает dict {doctype: [field, ...]} для create_custom_fields().

    Важно: _party_profile_fields() вызывается ЗАНОВО для каждого DocType —
    нельзя переиспользовать один и тот же список dict-ов между DocType,
    т.к. create_custom_fields может их мутировать.
    """
    # Поле проекта НЕ создаём: используется справочник заказчика Nexosz Project
    # (Link-поле custom_nexosz_project, заведено заказчиком на Lead/Deal/Contact/Org).
    return {
        # ---- CRM Lead ----
        "CRM Lead": (
            _party_profile_fields()
            + _pipeline_fields("call_outcome")
            + _bot_suggested_fields("pipeline_exit_reason")
            + _original_number_field("retell_agent_id")
            + _quote_summary_field("original_number")
            + _duplicate_fields("quote_requests_summary")
        ),

        # ---- CRM Deal ----
        "CRM Deal": (
            _party_profile_fields()
            + [{"fieldname": "attribution_source", "label": "Attribution Source",
                "fieldtype": "Small Text", "insert_after": "call_outcome",
                "description": "Что конкретно привело именно к этой сделке (живёт на Deal)"}]
            + _pipeline_fields("attribution_source")
            + _bot_suggested_fields("pipeline_exit_reason")
            + _quote_summary_field("retell_agent_id")
        ),

        # ---- CRM Organization ----
        # Обзвон в основном идёт по номерам компаний из базы, поэтому организации
        # тоже нужны поля «от бота на проверку» (иначе результату звонка некуда лечь).
        "CRM Organization": (
            _party_profile_fields()
            + _bot_suggested_fields("client_notes")
            + _quote_summary_field("retell_agent_id")
            + _duplicate_fields("quote_requests_summary")
        ),

        # ---- Contact (ядро Frappe) ----
        "Contact": (
            _party_profile_fields()
            # Штатное company_name — это просто текст. Отдельная ссылка на карточку
            # компании нужна, чтобы контакты реально «висели» на организации
            # и чтобы их можно было смапить при импорте.
            + [{"fieldname": "custom_organization", "label": "Organization Name",
                "fieldtype": "Link", "options": "CRM Organization",
                "insert_after": "company_name", "in_standard_filter": 1,
                "description": "Organization this contact belongs to"}]
            + _bot_suggested_fields("call_outcome")
            + _quote_summary_field("retell_agent_id")
            + _duplicate_fields("quote_requests_summary")
        ),

        # ---- CRM Call Log ----
        "CRM Call Log": [
            {"fieldname": "call_end_reason", "label": "End Reason", "fieldtype": "Data",
             "insert_after": "status", "read_only": 1, "in_standard_filter": 1,
             "description": "Почему звонок завершился (из Retell)"},
            {"fieldname": "session_outcome", "label": "Session Outcome",
             "fieldtype": "Data", "insert_after": "call_end_reason", "read_only": 1,
             "in_standard_filter": 1,
             "description": "Состоялся разговор или не дозвонились"},
            {"fieldname": "call_outcome", "label": "Call Outcome", "fieldtype": "Select",
             "options": CALL_OUTCOME_OPTIONS, "insert_after": "id"},
            {"fieldname": "transcript", "label": "Transcript", "fieldtype": "Long Text",
             "insert_after": "call_outcome", "read_only": 1},
            {"fieldname": "campaign_source", "label": "Campaign Source", "fieldtype": "Data",
             "insert_after": "transcript"},
        ] + _retell_id_fields("campaign_source"),

        # ---- CRM Deal Status: к какому пайплайну относится стадия ----
        # Заполняется автоматически из PIPELINES (setup/pipeline_ui.py).
        # Data, а не Select: одна стадия может входить в несколько пайплайнов
        # (например «Contract Signed» есть и в Sales, и в Sourcing).
        "CRM Deal Status": [
            {"fieldname": "pipeline", "label": "Pipeline", "fieldtype": "Data",
             "insert_after": "type", "read_only": 1, "no_copy": 1,
             "description": "Пайплайны, к которым относится стадия (заполняется автоматически)"},
        ],
    }
