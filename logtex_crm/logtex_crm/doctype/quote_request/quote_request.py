# -*- coding: utf-8 -*-
"""
Quote Request (ТЗ п.7).

Логика:
  * при создании со статусом «Новый запрос» — уведомить ответственного менеджера;
  * ручная конвертация в Deal (кнопка) — создаёт CRM Deal в Sales-пайплайне на стадии
    «Quote/Sample Sent», связывает и переводит запрос в статус «Конвертирован в Deal».
"""

import frappe
from frappe.model.document import Document

from logtex_crm.api import utils


class QuoteRequest(Document):
    def after_insert(self):
        if self.status == "Новый запрос":
            utils.notify_manager(
                self.doctype, self.name,
                subject=f"Новый Quote Request: {self.name}",
                message=_summary(self),
                user=self.responsible_manager or None,
            )


def _summary(doc):
    bits = []
    if doc.requested_product_text:
        bits.append(f"Запрошено: {doc.requested_product_text}")
    if doc.product_category:
        bits.append(f"Категория: {doc.product_category}")
    if doc.notes:
        bits.append(doc.notes)
    return "\n".join(bits) or "Новый товарный запрос."


@frappe.whitelist()
def convert_to_deal(quote_request):
    """Ручная конвертация Quote Request → CRM Deal (вызов из кнопки в карточке)."""
    qr = frappe.get_doc("Quote Request", quote_request)
    if qr.converted_deal:
        frappe.throw(f"Уже сконвертировано в сделку {qr.converted_deal}")

    deal = frappe.new_doc("CRM Deal")
    _apply(deal, {
        "organization": qr.organization,
        # проект у сделки живёт в custom_nexosz_project — раньше писали не в то поле
        "custom_nexosz_project": qr.project,
        "pipeline": "Sales (AMWALS)",
        "status": "Quote/Sample Sent",
        "account_status": "Negotiating",
        "responsible_manager": qr.responsible_manager,
        "lead_source_channel": "Outbound AI Call",
        "product_category": qr.product_category,
        # что именно просят — сразу в сделке, чтобы не открывать запрос
        "interest_summary": qr.requested_product_text,
        "client_notes": qr.notes,
        "interest_level": "High",
        "call_outcome": "Hot Request",
    })
    deal.flags.ignore_mandatory = True
    deal.insert(ignore_permissions=True)

    # Привязать первичный контакт к сделке, если структура это поддерживает.
    if qr.contact:
        _link_contact(deal, qr.contact)

    qr.db_set("converted_deal", deal.name, update_modified=False)
    qr.db_set("status", "Конвертирован в Deal")
    frappe.db.commit()
    return deal.name


def _link_contact(deal, contact):
    try:
        if deal.meta.has_field("contacts"):
            deal.append("contacts", {"contact": contact})
            deal.save(ignore_permissions=True)
        elif deal.meta.has_field("contact"):
            deal.db_set("contact", contact, update_modified=False)
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: link contact to deal")


def _apply(doc, values):
    meta = frappe.get_meta(doc.doctype)
    for field, value in values.items():
        if value is not None and meta.has_field(field):
            doc.set(field, value)


def auto_convert_if_enabled(quote_request):
    """
    Создать сделку сразу при появлении запроса — если включена галочка
    «Создавать сделку из запроса автоматически» в настройках Logtex CRM.
    По умолчанию выключено: сделки создаются кнопкой.
    """
    try:
        from logtex_crm.api import utils
        if not utils.get_settings().get("auto_deal_on_quote_request"):
            return None
        return convert_to_deal(quote_request)
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: auto convert quote request")
        return None
