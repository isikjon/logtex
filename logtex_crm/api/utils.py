# -*- coding: utf-8 -*-
"""
Общие утилиты middleware: доступ к настройкам, нормализация телефонов,
поиск карточек по номеру, уведомления ответственному менеджеру.

Замечание по именам полей Frappe CRM:
  Ссылки на стандартные поля (mobile_no, phone, lead_owner, ...) собраны здесь и
  используются через meta-проверки has_field(), поэтому код устойчив к отличиям версий.
"""

import frappe
from frappe.utils import today, now_datetime

SETTINGS_DT = "Logtex CRM Settings"


# --------------------------------------------------------------------------- #
# Настройки
# --------------------------------------------------------------------------- #
def get_settings():
    """Кэшированный singleton настроек."""
    return frappe.get_cached_doc(SETTINGS_DT)


# --------------------------------------------------------------------------- #
# Телефоны
# --------------------------------------------------------------------------- #
def normalize_phone(phone):
    """Только цифры. Для матчинга берём хвост (последние 10 цифр)."""
    if not phone:
        return ""
    return "".join(c for c in str(phone) if c.isdigit())


def phone_tail(phone, length=9):
    """
    Хвост номера для матчинга — последние 9 цифр (абонентский номер без кода страны
    и без междугородного «0»).

    Почему 9, а не 10: один и тот же номер приходит в разных форматах.
      международный  +381 64 123 45 67 -> 381641234567 -> хвост 641234567
      национальный    064 123 45 67    ->   0641234567 -> хвост 641234567
    При длине 10 эти два варианта давали РАЗНЫЕ хвосты (1641234567 и 0641234567),
    и звонок с номера в национальном формате не находил карточку — заводился дубль.
    Для US-номеров тоже сходится: +1 727 291 0098 и 7272910098 -> 272910098.
    """
    digits = normalize_phone(phone)
    return digits[-length:] if len(digits) >= length else digits


# --------------------------------------------------------------------------- #
# Поиск карточек по номеру
# --------------------------------------------------------------------------- #
def find_party_by_phone(phone):
    """
    Ищет существующие Contact / CRM Lead / CRM Deal по номеру.
    Возвращает dict: {"contact","lead","deal","primary_dt","primary_name"}.
    primary — то, к чему логичнее привязать звонок (Deal > Lead > Contact).
    """
    tail = phone_tail(phone)
    result = {"contact": None, "lead": None, "deal": None, "organization": None,
              "primary_dt": None, "primary_name": None}
    if not tail:
        return result

    like = f"%{tail}"

    # Contact (телефоны хранятся в дочернем Contact Phone).
    # Сравниваем по цифрам: в базе номер может быть с пробелами и скобками.
    try:
        rows = frappe.db.sql(
            f"""SELECT parent FROM `tabContact Phone`
                 WHERE phone IS NOT NULL AND phone != ''
                   AND {_digits_sql('`phone`')} LIKE %s
                 LIMIT 1""",
            (like,), as_dict=True,
        )
        if rows:
            result["contact"] = rows[0].parent
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: find contact by phone")

    # CRM Lead
    result["lead"] = _first_match_by_phone("CRM Lead", tail, ("mobile_no", "phone"))
    # CRM Deal
    result["deal"] = _first_match_by_phone("CRM Deal", tail, ("mobile_no", "phone"))
    # CRM Organization — обзвон идёт в основном по номерам компаний из базы,
    # поэтому телефон организации обязательно участвует в поиске.
    result["organization"] = _first_match_by_phone(
        "CRM Organization", tail, ("custom_phone", "mobile_phone", "whatsapp_no", "phone"))

    # приоритет: чем конкретнее карточка, тем выше (сделка → лид → контакт → компания)
    for key, dt in (("deal", "CRM Deal"), ("lead", "CRM Lead"),
                    ("contact", "Contact"), ("organization", "CRM Organization")):
        if result[key]:
            result["primary_dt"], result["primary_name"] = dt, result[key]
            break

    return result


def _digits_sql(column):
    """SQL-выражение: убрать из номера всё, кроме цифр (пробелы, дефисы, скобки, плюс).

    Номера в базе хранятся как их ввёл человек или как пришли из импорта:
    «00381 16 232041», «+48 22 731 54 55», «(495) 123-45-67». Сравнение «в лоб»
    по LIKE такие номера не находило — звонок уходил мимо карточки и заводился дубль.
    """
    expr = column
    for ch in (" ", "-", "(", ")", "+", ".", "/"):
        expr = f"REPLACE({expr}, '{ch}', '')"
    return expr


def _first_match_by_phone(doctype, tail, fieldnames):
    if not frappe.db.exists("DocType", doctype):
        return None
    meta = frappe.get_meta(doctype)
    table = f"tab{doctype}"
    for fieldname in fieldnames:
        if not meta.has_field(fieldname):
            continue
        try:
            rows = frappe.db.sql(
                f"""SELECT name FROM `{table}`
                     WHERE {fieldname} IS NOT NULL AND {fieldname} != ''
                       AND {_digits_sql(f'`{fieldname}`')} LIKE %s
                     ORDER BY modified DESC LIMIT 1""",
                (f"%{tail}",),
                as_dict=True,
            )
            if rows:
                return rows[0].name
        except Exception:
            frappe.log_error(frappe.get_traceback(), f"logtex_crm: match {doctype}.{fieldname}")
    return None


# --------------------------------------------------------------------------- #
# Ответственный менеджер + уведомления
# --------------------------------------------------------------------------- #
def default_manager():
    """
    Ответственный по умолчанию для всего, что создаёт бот.

    Телефония приходит в систему как гость (вебхуки открыты наружу), поэтому
    без этой настройки карточки и заявки оставались с владельцем Guest.
    Задаётся в Logtex CRM Settings → «Ответственный по умолчанию».
    """
    try:
        user = get_settings().get("default_manager")
    except Exception:
        return None
    if user and frappe.db.exists("User", user):
        return user
    return None


def resolve_manager(doc):
    """
    Кому уведомление. Приоритет: responsible_manager → владелец карточки →
    ответственный по умолчанию из настроек → Administrator.
    """
    for fieldname in ("responsible_manager", "lead_owner", "deal_owner"):
        if hasattr(doc, fieldname) and doc.get(fieldname):
            value = doc.get(fieldname)
            if value and value != "Guest":
                return value
    owner = getattr(doc, "owner", None)
    if owner and owner not in ("Administrator", "Guest"):
        return owner
    return default_manager() or "Administrator"


def notify_manager(reference_dt, reference_name, subject, message, user=None):
    """
    Создаёт ToDo (как в ТЗ) + Notification Log ответственному менеджеру.
    Не фатально: ошибки логируются, основной поток не рвётся.
    Управляется флагом notify_on_bot_suggestion в настройках.
    """
    settings = get_settings()
    if not settings.get("notify_on_bot_suggestion"):
        return

    if not user:
        try:
            doc = frappe.get_doc(reference_dt, reference_name)
            user = resolve_manager(doc)
        except Exception:
            user = "Administrator"

    # ToDo
    try:
        frappe.get_doc({
            "doctype": "ToDo",
            "allocated_to": user,
            "reference_type": reference_dt,
            "reference_name": reference_name,
            "priority": "Medium",
            "description": f"{subject}\n\n{message}",
        }).insert(ignore_permissions=True)
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: notify ToDo")

    # Notification Log (колокольчик в UI)
    try:
        frappe.get_doc({
            "doctype": "Notification Log",
            "for_user": user,
            "type": "Alert",
            "document_type": reference_dt,
            "document_name": reference_name,
            "subject": subject,
            "email_content": message,
        }).insert(ignore_permissions=True)
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: notify Notification Log")


# --------------------------------------------------------------------------- #
# doc_events на CRM Call Log
# --------------------------------------------------------------------------- #
def on_call_log_after_insert(doc, method=None):
    """
    Обновляет Last Contact Date на связанной карточке при появлении звонка.
    Ссылка берётся из reference_doctype/reference_docname (или links, если есть).
    """
    ref_dt = getattr(doc, "reference_doctype", None)
    ref_dn = getattr(doc, "reference_docname", None) or getattr(doc, "reference_name", None)
    if not (ref_dt and ref_dn):
        return
    try:
        meta = frappe.get_meta(ref_dt)
        if meta.has_field("last_contact_date"):
            frappe.db.set_value(ref_dt, ref_dn, "last_contact_date", today(),
                                update_modified=False)
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: update last_contact_date")


# --------------------------------------------------------------------------- #
# Конвертация Lead → Deal: переносим историю на сделку
# --------------------------------------------------------------------------- #
def on_deal_after_insert(doc, method=None):
    """
    При конвертации лида в сделку переносим на сделку историю звонков и заметок.
    Штатная конвертация CRM копирует поля (в т.ч. Summary/Interest), но НЕ переносит
    ни звонки (они привязаны к лиду через child-таблицу links), ни заметки
    (FCRM Note ссылается на лид). Из-за этого на сделке «пропадали» данные звонка.
    """
    lead = getattr(doc, "lead", None)
    if not lead:
        return
    try:
        # 1. Привязать звонки лида к сделке — CRM показывает звонки по links (Dynamic Link).
        call_logs = frappe.get_all(
            "Dynamic Link",
            filters={"parenttype": "CRM Call Log", "link_doctype": "CRM Lead",
                     "link_name": lead},
            pluck="parent",
        )
        for cl in set(call_logs):
            already = frappe.db.exists("Dynamic Link", {
                "parenttype": "CRM Call Log", "parent": cl,
                "link_doctype": "CRM Deal", "link_name": doc.name,
            })
            if already:
                continue
            clog = frappe.get_doc("CRM Call Log", cl)
            clog.append("links", {"link_doctype": "CRM Deal", "link_name": doc.name})
            clog.flags.ignore_mandatory = True
            clog.save(ignore_permissions=True)

        # 2. Перенести заметки лида на сделку (у FCRM Note одна ссылка — переставляем её).
        notes = frappe.get_all(
            "FCRM Note",
            filters={"reference_doctype": "CRM Lead", "reference_docname": lead},
            pluck="name",
        )
        for n in notes:
            frappe.db.set_value("FCRM Note", n, {
                "reference_doctype": "CRM Deal", "reference_docname": doc.name,
            }, update_modified=False)
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: deal convert carryover")
