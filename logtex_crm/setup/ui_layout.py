# -*- coding: utf-8 -*-
"""
Вывод кастомных полей в интерфейс Frappe CRM.

Frappe CRM не показывает Custom Fields автоматически: боковая панель карточки
(Side Panel) и форма создания (Quick Entry) описываются записями `CRM Fields Layout`.

Раскладка СВОЯ для каждой сущности, чтобы не было «солянки»:
  * Lead         — полный профиль (это и человек, и компания на входе)
  * Deal         — только сделка: классификация, пайплайн, работа по сделке
  * Contact      — человек: личные контакты и гео
  * Organization — компания: классификация и гео, без личных контактов

Сами поля из БД НЕ удаляются (в них уже могут быть данные) — мы лишь не выводим
лишнее в интерфейс. Идемпотентно: свои секции (name начинается с "logtex_")
каждый раз пересобираются, штатные секции CRM не трогаем.

Запуск вручную: bench --site <site> execute logtex_crm.setup.ui_layout.setup_layouts
"""

import json

import frappe

# --- переиспользуемые блоки полей -------------------------------------------------

_CLASSIFICATION = [
    "custom_nexosz_project", "counterparty_type", "business_field", "selling_buying_entity",
    "product_category", "account_status", "lead_source_channel",
]
_GEO = ["country", "region", "state"]
_PERSONAL = ["mobile_phone", "whatsapp_no", "linkedin", "facebook"]
_SOCIAL = ["linkedin", "facebook"]
_WORK = [
    "responsible_manager", "interest_level", "interest_summary",
    "last_contact_date", "campaign_source", "call_outcome", "client_notes",
]
_BOT = [
    "bot_review_status", "bot_suggested_contact_name", "bot_suggested_company",
    "bot_suggested_email", "bot_suggested_mobile",
    # содержание разговора и полная расшифровка прямо в карточке клиента
    "bot_call_summary", "bot_call_transcript",
    # история всех предложений бота: каждый звонок отдельной строкой
    "bot_suggestions",
    "retell_call_id", "retell_agent_id",
]

# Запросы на товар прямо на карточке (в CRM отдельной вкладки для них нет)
_QUOTES = ["quote_requests_summary"]

# Пометка возможного дубля — видна в карточке и фильтруется в списке
_DUP = ["is_possible_duplicate", "duplicate_of", "duplicate_reason"]


def _section(name, label, fields, opened=True):
    return {"name": name, "label": label, "fields": fields, "opened": opened}


# --- раскладки по сущностям --------------------------------------------------------

SIDE_PANEL = {
    # Лид: полный профиль
    "CRM Lead": [
        _section("logtex_project", "Project & Classification", _CLASSIFICATION + ["pipeline"]),
        _section("logtex_geo", "Geo & Contacts", _GEO + _PERSONAL),
        _section("logtex_work", "Client Work", _WORK + ["pipeline_exit_reason"]),
        _section("logtex_quotes", "Quote Requests", _QUOTES),
        _section("logtex_bot", "Bot Data (for review)", _BOT),
        _section("logtex_dup", "Duplicate Control", _DUP, opened=False),
    ],
    # Сделка: только про сделку, без личных контактов и гео
    "CRM Deal": [
        _section("logtex_project", "Project & Pipeline", [
            "custom_nexosz_project", "pipeline", "selling_buying_entity", "product_category",
            "counterparty_type",
        ]),
        _section("logtex_work", "Deal Work", [
            "responsible_manager", "interest_level", "interest_summary",
            "last_contact_date", "campaign_source", "call_outcome",
            "attribution_source", "pipeline_exit_reason", "client_notes",
        ]),
        _section("logtex_quotes", "Quote Requests", _QUOTES),
        _section("logtex_bot", "Bot Data (for review)", _BOT),
    ],
    # Контакт: человек
    "Contact": [
        _section("logtex_project", "Project & Organization",
                 ["custom_nexosz_project", "custom_organization", "responsible_manager"]),
        _section("logtex_geo", "Contacts & Geo", _PERSONAL + _GEO),
        _section("logtex_work", "Client Work", [
            "interest_level", "interest_summary", "last_contact_date", "client_notes",
        ]),
        _section("logtex_quotes", "Quote Requests", _QUOTES),
        _section("logtex_bot", "Bot Data (for review)", _BOT),
    ],
    # Организация: компания
    "CRM Organization": [
        _section("logtex_project", "Project & Classification", _CLASSIFICATION),
        _section("logtex_geo", "Geo & Contacts", _GEO + ["custom_phone", "mobile_phone",
                                                        "whatsapp_no"] + _SOCIAL),
        _section("logtex_work", "Client Work", [
            "responsible_manager", "interest_level", "interest_summary",
            "last_contact_date", "campaign_source", "call_outcome", "client_notes",
        ]),
        # обзвон идёт по номерам компаний — результат звонка должен быть виден здесь
        _section("logtex_quotes", "Quote Requests", _QUOTES),
        _section("logtex_bot", "Bot Data (for review)", _BOT),
        _section("logtex_dup", "Duplicate Control", _DUP, opened=False),
    ],
}

# Форма создания — компактный набор, только самое нужное на старте
QUICK_ENTRY = {
    "CRM Lead": [
        _section("logtex_project", "Project & Classification",
                 _CLASSIFICATION + ["pipeline", "responsible_manager", "country", "region"]),
    ],
    "CRM Deal": [
        _section("logtex_project", "Project & Pipeline",
                 ["custom_nexosz_project", "pipeline", "selling_buying_entity", "product_category",
                  "responsible_manager"]),
    ],
    "Contact": [
        _section("logtex_project", "Project & Contacts",
                 ["custom_nexosz_project", "custom_organization", "responsible_manager",
                  "mobile_phone", "whatsapp_no", "country", "region"]),
    ],
    "CRM Organization": [
        _section("logtex_project", "Project & Classification",
                 _CLASSIFICATION + ["country", "region", "responsible_manager"]),
    ],
}


def repair_layouts():
    """
    Починить раскладки, где секции лежат в массиве вкладок (или наоборот).
    Такой «смешанный» формат роняет серверный get_fields_layout, и форма
    создания/боковая панель перестают открываться.
    """
    fixed = []
    for name in frappe.get_all("CRM Fields Layout", pluck="name"):
        raw = frappe.db.get_value("CRM Fields Layout", name, "layout")
        if not raw:
            continue
        try:
            items = json.loads(raw)
        except Exception:
            continue
        if not isinstance(items, list) or not items:
            continue
        items = [i for i in items if isinstance(i, dict)]
        tabs = [i for i in items if "sections" in i]
        if not tabs:
            continue  # формат «плоских секций» — он валиден
        others = [i for i in items if "sections" not in i]
        if not others:
            continue  # уже чистый вкладочный формат
        for o in others:
            o.setdefault("columns", [])
        tabs[0]["sections"] = list(tabs[0].get("sections") or []) + others
        frappe.db.set_value("CRM Fields Layout", name, "layout",
                            json.dumps(tabs, ensure_ascii=False), update_modified=False)
        fixed.append(name)
    frappe.clear_cache()
    print("  repair_layouts:", fixed or "чинить нечего")
    return fixed


def setup_layouts():
    """Добавить наши секции во все целевые раскладки."""
    touched = []
    for dt, sections in SIDE_PANEL.items():
        if _apply(dt, "Side Panel", sections):
            touched.append(f"{dt} / Side Panel")
    for dt, sections in QUICK_ENTRY.items():
        if _apply(dt, "Quick Entry", sections):
            touched.append(f"{dt} / Quick Entry")

    frappe.db.commit()
    frappe.clear_cache()
    for item in touched:
        print("updated:", item)
    return touched


def _custom_fieldnames(dt):
    """Наши кастомные поля, реально существующие на этом DocType."""
    try:
        return set(frappe.get_all("Custom Field", filters={"dt": dt}, pluck="fieldname"))
    except Exception:
        return set()


def _apply(dt, layout_type, sections):
    name = f"{dt}-{layout_type}"
    if not frappe.db.exists("CRM Fields Layout", name):
        return False

    doc = frappe.get_doc("CRM Fields Layout", name)
    try:
        layout = json.loads(doc.layout) if doc.layout else []
    except Exception:
        layout = []
    if not isinstance(layout, list):
        return False

    available = _custom_fieldnames(dt)

    # Раскладка бывает ДВУХ форматов:
    #   «вкладки»: [{"name": ..., "sections": [ ... ]}, ...]
    #   «секции»:  [{"name": ..., "columns": [ ... ]}, ...]
    # Свои секции нужно класть ВНУТРЬ вкладки, если формат вкладочный. Иначе в
    # массиве вкладок оказывается секция без ключа "sections", и серверный
    # get_fields_layout падает с TypeError на `for section in tab.get("sections")`,
    # то есть форма создания (Quick Entry) вообще не открывается.
    tabbed = any(isinstance(t, dict) and "sections" in t for t in layout)

    # собрать наши секции
    new_sections = []
    for sec in sections:
        # не дублируем поля внутри секции и берём только реально существующие
        seen, fields = set(), []
        for f in sec["fields"]:
            if f in available and f not in seen:
                seen.add(f)
                fields.append(f)
        if not fields:
            continue
        new_sections.append({
            "label": sec["label"],
            "name": sec["name"],
            "opened": sec.get("opened", True),
            "columns": [{"name": sec["name"] + "_col", "fields": fields}],
        })

    def _is_ours(item):
        return str((item or {}).get("name", "")).startswith("logtex_")

    if tabbed:
        # чистим свои секции внутри вкладок и снаружи, затем добавляем в первую вкладку
        layout = [t for t in layout if isinstance(t, dict) and not _is_ours(t)]
        tabs = [t for t in layout if "sections" in t]
        # «осиротевшие» секции (наследие прежней логики) переносим в первую вкладку
        orphan_sections = [t for t in layout if "sections" not in t and "columns" in t]
        if not tabs:
            tabs = [{"name": "first_tab", "sections": []}]
        for t in tabs:
            t["sections"] = [s for s in (t.get("sections") or []) if not _is_ours(s)]
        tabs[0]["sections"] = list(tabs[0]["sections"]) + orphan_sections + new_sections
        layout = tabs
    else:
        layout = [s for s in layout if isinstance(s, dict) and not _is_ours(s)]
        layout += new_sections

    doc.layout = json.dumps(layout, ensure_ascii=False)
    doc.save(ignore_permissions=True)
    return True
