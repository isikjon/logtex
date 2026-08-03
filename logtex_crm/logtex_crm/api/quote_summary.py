# -*- coding: utf-8 -*-
"""
Список запросов (Quote Request) прямо на карточке в CRM.

Зачем: запросы живут отдельной сущностью в админке, и с карточки компании
в CRM их не было видно. Вкладки в интерфейсе CRM зашиты в коде приложения,
поэтому вместо правки чужого кода выводим готовый список в поле карточки —
оно обновляется само при создании и изменении запроса.
"""

import frappe

FIELD = "quote_requests_summary"
_STATUS_COLOR = {
    "Новый запрос": "#f59e0b",
    "Quote отправлен": "#3b82f6",
    "Конвертирован": "#16a34a",
    "Отклонён": "#9ca3af",
}


def _rows_for(dt, name):
    """Запросы, относящиеся к этой карточке."""
    filters = None
    if dt == "CRM Organization":
        filters = {"organization": name}
    elif dt == "Contact":
        filters = {"contact": name}
    elif dt in ("CRM Deal", "CRM Lead"):
        org = frappe.db.get_value(dt, name, "organization")
        if not org:
            return []
        filters = {"organization": org}
    if not filters:
        return []
    return frappe.get_all(
        "Quote Request", filters=filters,
        fields=["name", "creation", "requested_product_text", "status",
                "caller_name", "converted_deal"],
        order_by="creation desc", limit_page_length=0)


def _html(rows):
    if not rows:
        return ""
    parts = ['<div style="font-size:12px">']
    for r in rows:
        when = frappe.utils.format_datetime(r.creation, "dd.MM HH:mm")
        color = _STATUS_COLOR.get(r.status, "#6b7280")
        who = f" · {frappe.utils.escape_html(r.caller_name)}" if r.caller_name else ""
        deal = ""
        if r.converted_deal:
            deal = (f' · <a href="/crm/deals/{r.converted_deal}">'
                    f'{frappe.utils.escape_html(r.converted_deal)}</a>')
        parts.append(
            f'<div style="padding:4px 0;border-bottom:1px solid #eee">'
            f'<a href="/app/quote-request/{r.name}"><b>{r.name}</b></a>'
            f' <span style="color:{color}">● {frappe.utils.escape_html(r.status or "")}</span>'
            f'<br>{frappe.utils.escape_html(r.requested_product_text or "")}'
            f'<br><span style="color:#6b7280">{when}{who}{deal}</span>'
            f'</div>')
    parts.append("</div>")
    return "".join(parts)


def refresh(dt, name):
    """Пересобрать список запросов на одной карточке."""
    try:
        if not frappe.db.exists(dt, name):
            return
        if not frappe.get_meta(dt).has_field(FIELD):
            return
        html = _html(_rows_for(dt, name))
        if frappe.db.get_value(dt, name, FIELD) != html:
            frappe.db.set_value(dt, name, FIELD, html, update_modified=False)
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: refresh quote summary")


def on_quote_change(doc, method=None):
    """doc_event на Quote Request: обновить карточки, которых он касается."""
    targets = []
    if doc.get("organization"):
        targets.append(("CRM Organization", doc.organization))
        for dt in ("CRM Deal", "CRM Lead"):
            for n in frappe.get_all(dt, filters={"organization": doc.organization},
                                    pluck="name"):
                targets.append((dt, n))
    if doc.get("contact"):
        targets.append(("Contact", doc.contact))
    for dt, name in targets:
        refresh(dt, name)


def rebuild_all():
    """Разовая пересборка на всех карточках."""
    done = 0
    for dt in ("CRM Organization", "Contact", "CRM Deal", "CRM Lead"):
        if not frappe.get_meta(dt).has_field(FIELD):
            continue
        for name in frappe.get_all(dt, pluck="name"):
            before = frappe.db.get_value(dt, name, FIELD)
            refresh(dt, name)
            if frappe.db.get_value(dt, name, FIELD) != before:
                done += 1
    frappe.db.commit()
    print(f"  rebuild_all: обновлено карточек {done}")
    return done
