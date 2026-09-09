# -*- coding: utf-8 -*-
"""
Привязка входящих писем к карточкам CRM по адресу отправителя.

Frappe тянет письма в Communication, но без ссылки на карточку они видны только
в общем списке писем. Здесь ищем по email отправителя Contact/Lead/Deal и
проставляем reference_doctype/reference_docname — письмо появляется во вкладке
Emails на карточке.

Хук: doc_events Communication after_insert.
Разовый прогон по старым письмам: bench execute logtex_crm.api.email_link.backfill
"""

import frappe


def _find_card_by_email(email):
    """Ищем карточку по email: Contact → Lead → Deal (через контакт)."""
    if not email:
        return None, None
    email = email.strip().lower()

    # 1. Контакт по email
    contact = frappe.db.get_value("Contact Email", {"email_id": email}, "parent")
    if contact:
        # если контакт уже привязан к сделке — письмо логичнее показать на сделке
        deal = frappe.db.get_value("CRM Contacts", {"contact": contact}, "parent")
        if deal and frappe.db.exists("CRM Deal", deal):
            return "CRM Deal", deal
        return "Contact", contact

    # 2. Лид по email
    lead = frappe.db.get_value("CRM Lead", {"email": email, "converted": 0}, "name") \
        or frappe.db.get_value("CRM Lead", {"email": email}, "name")
    if lead:
        return "CRM Lead", lead

    # 3. Организация по email
    if frappe.get_meta("CRM Organization").has_field("custom_email"):
        org = frappe.db.get_value("CRM Organization", {"custom_email": email}, "name")
        if org:
            return "CRM Organization", org

    return None, None


def link_incoming_email(doc, method=None):
    """after_insert на Communication: привязать письмо к карточке по отправителю."""
    if doc.communication_type != "Communication" or doc.communication_medium != "Email":
        return
    if doc.reference_doctype and doc.reference_name:
        return  # уже привязано

    # для входящего берём отправителя, для исходящего — получателя
    address = doc.sender if doc.sent_or_received == "Received" else (doc.recipients or "")
    address = (address or "").split(",")[0].strip()
    # вычленяем адрес из "Имя <mail@dom>"
    if "<" in address and ">" in address:
        address = address.split("<", 1)[1].split(">", 1)[0]

    try:
        dt, name = _find_card_by_email(address)
        if dt and name:
            frappe.db.set_value("Communication", doc.name, {
                "reference_doctype": dt, "reference_name": name,
            }, update_modified=False)
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: link incoming email")


def backfill(limit=2000):
    """Разово привязать уже загруженные письма."""
    rows = frappe.get_all(
        "Communication",
        filters={"communication_type": "Communication", "communication_medium": "Email",
                 "reference_doctype": ["in", ["", None]]},
        fields=["name", "sender", "recipients", "sent_or_received"],
        limit=limit,
    )
    linked = 0
    for r in rows:
        address = r.sender if r.sent_or_received == "Received" else (r.recipients or "")
        address = (address or "").split(",")[0].strip()
        if "<" in address and ">" in address:
            address = address.split("<", 1)[1].split(">", 1)[0]
        dt, name = _find_card_by_email(address)
        if dt and name:
            frappe.db.set_value("Communication", r.name, {
                "reference_doctype": dt, "reference_name": name,
            }, update_modified=False)
            linked += 1
    frappe.db.commit()
    print(f"  писем привязано к карточкам: {linked} из {len(rows)}")
    return linked
