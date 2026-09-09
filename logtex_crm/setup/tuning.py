# -*- coding: utf-8 -*-
"""
Разовые операции донастройки (НЕ в install, чтобы не затирать правки заказчика).

Запуск:
  bench --site <site> execute logtex_crm.setup.tuning.apply_mandatory
  bench --site <site> execute logtex_crm.setup.tuning.reset_industry
"""

import frappe

# Обязательные поля. project заказчик ведёт своим справочником Nexosz Project
# (custom_nexosz_project). На Lead/Deal/Contact она уже сделала его обязательным;
# добираем Organization.
MANDATORY = {
    "CRM Organization": ["custom_nexosz_project"],
}

# Старое Select-значение project -> запись справочника Nexosz Project
PROJECT_VALUE_MAP = {"LUX": "Lux-Haba"}

# Справочник Industry под пищёвку/торговлю (вместо ~50 дефолтов Frappe)
INDUSTRY_VALUES = [
    "Berries",
    "Ingredients",
    "Supplements",
    "Food & Beverage",
    "Agriculture",
    "Retail & Wholesale",
    "HoReCa",
    "E-commerce",
    "Logistics",
    "Manufacturing",
    "Distribution",
]

# Стандартный список Industry от Frappe CRM — для восстановления (заказчик просил вернуть)
DEFAULT_INDUSTRIES = [
    "Accounting", "Advertising", "Aerospace", "Agriculture", "Airline",
    "Apparel & Accessories", "Automotive", "Banking", "Beverage & Tobacco",
    "Biotechnology", "Broadcasting", "Brokerage", "Chemical", "Computer",
    "Consulting", "Consumer Products", "Cosmetics", "Defense", "Department Stores",
    "Education", "Electronics", "Energy", "Entertainment & Leisure",
    "Executive Search", "Financial Services", "Food", "Food Manufacturer",
    "Grocery", "Health Care", "Internet Publishing", "Investment Banking", "Legal",
    "Manufacturing", "Motion Picture & Video", "Music", "Newspaper Publishers",
    "Online Auctions", "Pension Funds", "Pharmaceuticals", "Private Equity",
    "Publishing", "Real Estate", "Retail & Wholesale",
    "Securities & Commodity Exchanges", "Service", "Soap & Detergent", "Software",
    "Sports", "Technology", "Telecommunications", "Television", "Transportation",
    "Venture Capital",
]


def restore_industry():
    """Вернуть стандартный список Industry (заказчик не просил чистить)."""
    if not frappe.db.exists("DocType", "CRM Industry"):
        return
    meta = frappe.get_meta("CRM Industry")
    autoname = (meta.autoname or "")
    label_field = autoname.split(":", 1)[1] if autoname.startswith("field:") else None
    added = 0
    for value in DEFAULT_INDUSTRIES:
        if frappe.db.exists("CRM Industry", value):
            continue
        doc = frappe.new_doc("CRM Industry")
        if label_field and meta.has_field(label_field):
            doc.set(label_field, value)
        else:
            doc.name = value
        doc.flags.ignore_mandatory = True
        doc.insert(ignore_permissions=True, ignore_if_duplicate=True)
        added += 1
    frappe.db.commit()
    frappe.clear_cache()
    print(f"industry restored: +{added} (всего {frappe.db.count('CRM Industry')})")


def apply_mandatory():
    """Проставить reqd=1 на существующих Custom Field (create_custom_fields с update=False их не трогает)."""
    changed = []
    for dt, fields in MANDATORY.items():
        for fn in fields:
            name = frappe.db.get_value("Custom Field", {"dt": dt, "fieldname": fn}, "name")
            if name:
                frappe.db.set_value("Custom Field", name, "reqd", 1, update_modified=False)
                changed.append(f"{dt}.{fn}")
    frappe.db.commit()
    frappe.clear_cache()
    print("mandatory applied:", changed)
    return changed


def ensure_telephony_mediums():
    """
    Добавить Zadarma и Retell в опции CRM Call Log.telephony_medium.
    Иначе вставка звонка падает: 'Telephony Medium cannot be Zadarma'.
    Безопасно и аддитивно — можно звать на каждой миграции.
    """
    dt, fn = "CRM Call Log", "telephony_medium"
    meta = frappe.get_meta(dt)
    if not meta.has_field(fn):
        return

    current = (meta.get_field(fn).options or "").split("\n")
    opts, seen = [], set()
    for o in current + ["Zadarma", "Retell"]:
        o = o.strip()
        key = o.lower()
        if key not in seen:
            seen.add(key)
            opts.append(o)
    value = "\n".join(opts)

    existing = frappe.db.get_value(
        "Property Setter",
        {"doc_type": dt, "field_name": fn, "property": "options"}, "name",
    )
    if existing:
        ps = frappe.get_doc("Property Setter", existing)
    else:
        ps = frappe.new_doc("Property Setter")
        ps.doctype_or_field = "DocField"
        ps.doc_type = dt
        ps.field_name = fn
        ps.property = "options"
        ps.property_type = "Text"
    ps.value = value
    ps.flags.ignore_permissions = True
    (ps.save if existing else ps.insert)(ignore_permissions=True)
    frappe.clear_cache()
    print("telephony_medium options:", value.replace("\n", "|"))


def configure_zadarma(key=None, secret=None):
    """
    Сохранить ключи Zadarma, включить интеграцию, засеять маппинг номеров.
    Project в маппинге — ПРОВИЗОРНЫЙ, требует подтверждения заказчика
    (один номер = один проект).
    """
    s = frappe.get_single("Logtex CRM Settings")
    if key:
        s.zadarma_api_key = key
    if secret:
        s.zadarma_api_secret = secret  # Password — Frappe зашифрует при save
    s.zadarma_enabled = 1

    existing = {(r.did_number or "").strip() for r in (s.number_map or [])}
    # Значения project — записи справочника Nexosz Project (подтверждено заказчиком)
    rows = [
        {"did_number": "48222662063", "phone_prefix": "+48", "project": "Lux-Haba",
         "language": "PL", "label": "Warsaw"},
        {"did_number": "17272910098", "phone_prefix": "+1", "project": "Amwals",
         "language": "EN", "label": "US"},
    ]
    for row in rows:
        if row["did_number"] not in existing:
            s.append("number_map", row)

    s.save(ignore_permissions=True)
    frappe.db.commit()
    frappe.clear_cache()
    print("zadarma: enabled, numbers in map =", len(s.number_map or []))


def configure_retell(key=None, from_number="+48222662063"):
    """Сохранить ключ Retell, включить, прописать исходящих ботов в маппинг номеров."""
    # исходящий бот на номер (для обзвонов по умолчанию)
    OUT_AGENT = {
        "48222662063": "agent_4cc0d64d03cbd9db903d5a0a43",   # Haba Out (PL)
        "17272910098": "agent_55e5ba7161f900bb288800ea22",   # Amwals Out (US)
    }
    s = frappe.get_single("Logtex CRM Settings")
    if key:
        s.retell_api_key = key
    s.retell_enabled = 1
    if from_number:
        s.retell_default_from_number = from_number
    for row in (s.number_map or []):
        aid = OUT_AGENT.get((row.did_number or "").strip())
        if aid:
            row.retell_agent_id = aid
    s.save(ignore_permissions=True)
    frappe.db.commit()
    frappe.clear_cache()
    print("retell: enabled, from =", s.retell_default_from_number)


def zadarma_check():
    """Проверка через код приложения: читает сохранённые ключи и зовёт баланс."""
    frappe.clear_cache()
    from logtex_crm.api import zadarma
    return zadarma._zadarma_api("GET", "/v1/info/balance/")


def contact_project_optional():
    """
    Проект в контакте: НЕ обязателен (подтягивается из организации автоматически,
    а если взять неоткуда — остаётся пустым). Согласовано с заказчиком.
    """
    name = frappe.db.get_value(
        "Custom Field", {"dt": "Contact", "fieldname": "custom_nexosz_project"}, "name"
    )
    if name:
        frappe.db.set_value("Custom Field", name, "reqd", 0, update_modified=False)
        frappe.db.commit()
        frappe.clear_cache()
        print("Contact.custom_nexosz_project -> необязательное")
    return bool(name)


def grant_import():
    """Разрешить импорт (из Excel) для CRM Organization / Lead / Contact."""
    from frappe.permissions import update_permission_property
    for dt in ("CRM Organization", "CRM Lead", "Contact"):
        for role in ("System Manager", "Sales Manager", "Sales User"):
            try:
                update_permission_property(dt, role, 0, "import", 1)
            except Exception:
                frappe.log_error(frappe.get_traceback(), f"grant import {dt}/{role}")
    frappe.db.commit()
    frappe.clear_cache()
    print("import разрешён для CRM Organization / Lead / Contact")


def backfill_call_links():
    """Проставить дочернюю таблицу links существующим звонкам (иначе не видны на карточке)."""
    rows = frappe.db.sql(
        """SELECT name, reference_doctype, reference_docname FROM `tabCRM Call Log`
           WHERE reference_docname IS NOT NULL AND reference_docname != ''""",
        as_dict=True,
    )
    added = 0
    for r in rows:
        exists = frappe.db.exists("Dynamic Link", {
            "parent": r.name, "parenttype": "CRM Call Log", "link_name": r.reference_docname,
        })
        if exists:
            continue
        try:
            doc = frappe.get_doc("CRM Call Log", r.name)
            doc.append("links", {"link_doctype": r.reference_doctype,
                                 "link_name": r.reference_docname})
            doc.flags.ignore_mandatory = True
            doc.save(ignore_permissions=True)
            added += 1
        except Exception:
            frappe.log_error(frappe.get_traceback(), f"backfill link {r.name}")
    frappe.db.commit()
    print(f"call links backfilled: {added}")


def org_project_optional():
    """
    Проект в организации: НЕ обязателен (подтягивается из лида автоматически).
    Иначе конвертация Lead→Deal падает: там создаётся организация без проекта.
    """
    name = frappe.db.get_value(
        "Custom Field", {"dt": "CRM Organization", "fieldname": "custom_nexosz_project"}, "name"
    )
    if name:
        frappe.db.set_value("Custom Field", name, "reqd", 0, update_modified=False)
        frappe.db.commit()
        frappe.clear_cache()
        print("CRM Organization.custom_nexosz_project -> необязательное")
    return bool(name)


def fix_campaign_projects():
    """Перевести старые значения project в кампаниях на записи Nexosz Project."""
    updated = 0
    for row in frappe.get_all("Call Campaign", fields=["name", "project"]):
        if not row.project:
            continue
        val = PROJECT_VALUE_MAP.get(row.project, row.project)
        if not frappe.db.exists("Nexosz Project", val):
            val = None  # старое значение не существует в справочнике — очищаем
        frappe.db.set_value("Call Campaign", row.name, "project", val, update_modified=False)
        updated += 1
    frappe.db.commit()
    print(f"call campaigns updated: {updated}")
    return updated


def consolidate_project():
    """
    Разово: убрать наше Select-поле `project`, перенеся данные в справочник
    заказчика Nexosz Project (Link-поле custom_nexosz_project). Один проект — одно поле.
    """
    doctypes = [
        "CRM Lead", "CRM Deal", "Contact", "CRM Organization",
        "CRM Task", "FCRM Note", "CRM Call Log",
    ]
    migrated, removed = 0, []
    for dt in doctypes:
        old_cf = frappe.db.get_value("Custom Field", {"dt": dt, "fieldname": "project"}, "name")
        has_new = frappe.get_meta(dt).has_field("custom_nexosz_project")

        # 1) перенести значения (LUX -> Lux-Haba), только где новое пусто и запись валидна
        if old_cf and has_new:
            rows = frappe.db.sql(
                f"""SELECT name, project FROM `tab{dt}`
                    WHERE project IS NOT NULL AND project != ''
                      AND (custom_nexosz_project IS NULL OR custom_nexosz_project = '')""",
                as_dict=True,
            )
            for r in rows:
                val = PROJECT_VALUE_MAP.get(r.project, r.project)
                if frappe.db.exists("Nexosz Project", val):
                    frappe.db.set_value(dt, r.name, "custom_nexosz_project", val,
                                        update_modified=False)
                    migrated += 1

        # 2) удалить наше поле project
        if old_cf:
            frappe.delete_doc("Custom Field", old_cf, ignore_permissions=True, force=1)
            removed.append(dt)

    # 3) значения в маппинге номеров -> записи Nexosz Project
    s = frappe.get_single("Logtex CRM Settings")
    for row in (s.number_map or []):
        if row.project in PROJECT_VALUE_MAP:
            row.project = PROJECT_VALUE_MAP[row.project]
    s.save(ignore_permissions=True)

    frappe.db.commit()
    frappe.clear_cache()
    print(f"project consolidated: migrated {migrated} records; field removed from {removed}")
    return {"migrated": migrated, "removed_from": removed}


def reset_industry():
    """Очистить справочник CRM Industry и засеять кураторский список."""
    if not frappe.db.exists("DocType", "CRM Industry"):
        print("CRM Industry не найден")
        return

    # 1) снять ссылки, чтобы удаление не падало на связях
    for ref_dt in ("CRM Lead", "CRM Deal", "CRM Organization"):
        meta = frappe.get_meta(ref_dt)
        if meta.has_field("industry"):
            frappe.db.sql(
                f"UPDATE `tab{ref_dt}` SET industry=NULL"
            )

    # 2) удалить существующие значения
    removed = 0
    for name in frappe.get_all("CRM Industry", pluck="name"):
        try:
            frappe.delete_doc("CRM Industry", name, force=1, ignore_permissions=True)
            removed += 1
        except Exception:
            frappe.log_error(frappe.get_traceback(), f"logtex_crm: del industry {name}")

    # 3) засеять кураторский список
    meta = frappe.get_meta("CRM Industry")
    autoname = (meta.autoname or "")
    label_field = autoname.split(":", 1)[1] if autoname.startswith("field:") else None
    added = 0
    for value in INDUSTRY_VALUES:
        if frappe.db.exists("CRM Industry", value):
            continue
        doc = frappe.new_doc("CRM Industry")
        if label_field and meta.has_field(label_field):
            doc.set(label_field, value)
        else:
            doc.name = value
        doc.flags.ignore_mandatory = True
        doc.insert(ignore_permissions=True, ignore_if_duplicate=True)
        added += 1

    frappe.db.commit()
    frappe.clear_cache()
    print(f"industry: removed {removed}, added {added}")
    return {"removed": removed, "added": added}
