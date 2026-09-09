# -*- coding: utf-8 -*-
"""
Call Campaign (ТЗ п.5) — исходящий обзвон через Retell Batch Call API.

Кнопка «Запустить» на форме вызывает launch() → api.retell.create_batch_call().
Обратный синк статуса приходит webhook'ом Retell (см. api/retell.post_call) и/или
подстраховывается scheduler'ом reconcile_running_campaigns().
"""

import frappe
from frappe.model.document import Document


class CallCampaign(Document):
    def validate(self):
        # Нормализуем и валидируем номера.
        for row in (self.leads or []):
            if row.phone:
                row.phone = row.phone.strip()


@frappe.whitelist()
def launch(campaign):
    """Запуск обзвона (вызов из кнопки формы)."""
    from logtex_crm.api import retell
    return retell.create_batch_call(campaign)


@frappe.whitelist()
def populate_from_filter(campaign, source_doctype, project=None, account_status=None,
                         country=None, product_category=None, counterparty_type=None,
                         business_field=None, industry=None, names=None):
    """
    Собрать номера в кампанию по фильтру: страна, товар, тип контрагента, статус, проект.
    Источник — компании, лиды, сделки или контакты.

    Это и есть «выделить по фильтрам нужные компании и запустить по ним обзвон».
    Можно также передать names — список конкретных выбранных записей.
    Дубли по номеру не добавляются.
    """
    from logtex_crm.api.utils import phone_tail

    if source_doctype not in ("CRM Lead", "CRM Deal", "CRM Organization", "Contact"):
        frappe.throw("Недопустимый источник")

    doc = frappe.get_doc("Call Campaign", campaign)
    meta = frappe.get_meta(source_doctype)

    filters = {}
    for field, value in (
        ("custom_nexosz_project", project),
        ("account_status", account_status),
        ("country", country),
        ("product_category", product_category),
        ("counterparty_type", counterparty_type),
        ("business_field", business_field),
        ("industry", industry),
    ):
        if value and meta.has_field(field):
            filters[field] = value
    if names:
        if isinstance(names, str):
            names = frappe.parse_json(names)
        filters["name"] = ["in", names]

    phone_fields = [f for f in ("custom_phone", "mobile_no", "phone", "mobile_phone",
                                "whatsapp_no")
                    if meta.has_field(f)]
    if not phone_fields:
        frappe.throw(f"У {source_doctype} нет телефонных полей")

    name_field = next((f for f in ("lead_name", "organization_name", "first_name", "title")
                       if meta.has_field(f)), "name")

    rows = frappe.get_all(source_doctype, filters=filters,
                          fields=["name", name_field] + phone_fields,
                          limit_page_length=0)

    # У контакта телефоны хранятся в дочерней таблице Contact Phone, а поля
    # mobile_no/phone на самой карточке часто пустые (так приходят из импорта).
    # Без этого выборка по контактам возвращала почти ничего.
    child_phones = {}
    if source_doctype == "Contact" and rows:
        for cp in frappe.get_all(
                "Contact Phone",
                filters={"parent": ["in", [r.name for r in rows]]},
                fields=["parent", "phone", "is_primary_mobile_no", "is_primary_phone"],
                order_by="is_primary_mobile_no desc, is_primary_phone desc, idx asc"):
            child_phones.setdefault(cp.parent, cp.phone)

    existing = {phone_tail(r.phone) for r in (doc.leads or []) if r.phone}
    added = 0
    for r in rows:
        phone = next((r.get(pf) for pf in phone_fields if r.get(pf)), None)
        if not phone:
            phone = child_phones.get(r.name)
        if not phone:
            continue
        tail = phone_tail(phone)
        if not tail or tail in existing:
            continue
        existing.add(tail)
        # у части контактов имя пустое — тогда показываем имя записи,
        # иначе в списке обзвона строка выглядит безымянной
        title = r.get(name_field) or r.name
        doc.append("leads", {
            "phone": phone,
            "lead_name": title,
            "reference_doctype": source_doctype,
            "reference_docname": r.name,
        })
        added += 1

    doc.save(ignore_permissions=True)
    frappe.db.commit()
    return {"added": added, "total": len(doc.leads or [])}
