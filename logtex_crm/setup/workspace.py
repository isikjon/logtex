# -*- coding: utf-8 -*-
"""
Раздел «Logtex CRM» в боковом меню админки.

Проблема: Quote Request, Call Campaign и настройки жили только по прямым ссылкам —
в меню их не было, и заказчик их «не видел». Здесь собираем их в один рабочий
раздел, чтобы находились обычной навигацией.

Запуск: bench --site <site> execute logtex_crm.setup.workspace.setup_workspace
"""

import json

import frappe

WORKSPACE = "Logtex CRM"

# (label, doctype/report, тип, описание)
CARDS = [
    ("Calls & Requests", [
        ("Quote Request", "Quote Request", "DocType",
         "Запросы на товар, созданные ботом по итогам звонка"),
        ("Call Campaign", "Call Campaign", "DocType",
         "Кампании исходящего обзвона (сбор номеров по фильтру и запуск)"),
        ("Call Logs", "CRM Call Log", "DocType",
         "Все звонки: запись, расшифровка, привязка к карточке"),
    ]),
    ("Data Quality", [
        ("Duplicate Organizations", "Duplicate Organizations", "Report",
         "Отчёт: компании-дубли по названию, сайту, телефону и email"),
        ("Organizations", "CRM Organization", "DocType", "Компании"),
        ("Contacts", "Contact", "DocType", "Контакты"),
    ]),
    ("Setup", [
        ("Logtex CRM Settings", "Logtex CRM Settings", "DocType",
         "Интеграции: Zadarma, Retell, уведомления, дубли"),
        ("Nexosz Project", "Nexosz Project", "DocType", "Справочник проектов"),
        ("Deal Status", "CRM Deal Status", "DocType",
         "Стадии сделок и их привязка к пайплайну"),
        ("Lead Status", "CRM Lead Status", "DocType",
         "Стадии лидов и их привязка к пайплайну"),
    ]),
]


def _exists(target, kind):
    dt = "Report" if kind == "Report" else "DocType"
    return bool(frappe.db.exists(dt, target))


def setup_workspace():
    doc = frappe.get_doc("Workspace", WORKSPACE) if frappe.db.exists("Workspace", WORKSPACE) \
        else frappe.new_doc("Workspace")
    doc.name = WORKSPACE
    doc.title = WORKSPACE
    doc.label = WORKSPACE
    doc.module = "Logtex CRM"
    doc.public = 1
    doc.icon = "phone"
    if doc.meta.has_field("sequence_id"):
        doc.sequence_id = 1.0

    doc.set("links", [])
    content = []
    skipped = []

    for card_label, items in CARDS:
        available = [(lbl, tgt, kind, desc) for lbl, tgt, kind, desc in items
                     if _exists(tgt, kind)]
        if not available:
            continue
        # заголовок группы
        doc.append("links", {
            "type": "Card Break",
            "label": card_label,
            "hidden": 0,
            "onboard": 0,
        })
        for lbl, tgt, kind, desc in available:
            doc.append("links", {
                "type": "Link",
                "link_type": kind,
                "link_to": tgt,
                "label": lbl,
                "description": desc,
                "hidden": 0,
                "onboard": 0,
                "is_query_report": 0,
            })
        content.append({"id": card_label, "type": "card", "data": {
            "card_name": card_label, "col": 4}})
        skipped += [t for _, t, k, _ in items if not _exists(t, k)]

    # новый формат раскладки рабочего пространства
    if doc.meta.has_field("content"):
        blocks = [{"id": "logtex_header", "type": "header",
                   "data": {"text": "<span class='h4'>Logtex CRM</span>", "col": 12}}]
        blocks += content
        doc.content = json.dumps(blocks)

    doc.flags.ignore_permissions = True
    doc.flags.ignore_mandatory = True
    doc.save(ignore_permissions=True) if not doc.is_new() else doc.insert(
        ignore_permissions=True)
    frappe.db.commit()
    frappe.clear_cache()

    print(f"  раздел «{WORKSPACE}» создан, ссылок: "
          f"{len([l for l in doc.links if l.type == 'Link'])}")
    if skipped:
        print(f"  пропущено (нет в системе): {sorted(set(skipped))}")
    return doc.name


def show():
    """Что видно в меню."""
    if not frappe.db.exists("Workspace", WORKSPACE):
        print("  раздела нет")
        return
    doc = frappe.get_doc("Workspace", WORKSPACE)
    print(f"  {WORKSPACE} (public={doc.public})")
    for l in doc.links:
        if l.type == "Card Break":
            print(f"    [{l.label}]")
        else:
            print(f"      {l.label} -> /app/{frappe.scrub(l.link_to).replace('_', '-')}")
