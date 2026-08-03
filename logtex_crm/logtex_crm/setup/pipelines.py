# -*- coding: utf-8 -*-
"""
Настройка 4 пайплайнов из ТЗ.

Ограничение Frappe CRM: единый глобальный набор статусов (CRM Deal Status / CRM Lead Status).
Наш подход (best-practice под это ограничение):
  1. Кастомное поле `pipeline` (Select) на Lead/Deal определяет, к какому пайплайну относится карточка.
  2. `account_status` / статусы CRM несут стадию.
  3. Kanban фильтруется по `pipeline`. Финальная визуальная настройка колонок — в UI Frappe CRM.

Стадии всех пайплайнов сидим в CRM Deal Status (union), чтобы они были доступны в kanban.
Сид идемпотентный и НЕ фатальный: если структура status-DocType на конкретной версии CRM иная —
пишем в error log и продолжаем (поле `pipeline` всё равно работает).
"""

import frappe

# Причина выхода обязательна на этих «терминальных отвалах» (ветка Lost/Rejected/Churned).
EXIT_STAGES = {"Lost", "Rejected", "Churned/Inactive"}
WON_STAGES = {"Won", "Active Supplier", "Repeat Customer", "Contract Signed"}

PIPELINES = {
    # Sales Pipeline (AMWALS)
    "Sales (AMWALS)": [
        "New Lead", "Qualified", "Quote/Sample Sent", "Negotiation",
        "Contract Signed", "Won", "Lost",
    ],
    # Sourcing / Procurement Pipeline (AMWALS)
    "Sourcing / Procurement (AMWALS)": [
        "Initial Contact", "Quote/Sample Requested", "Quote/Sample Received",
        "Price Negotiation", "Contract Signed", "Active Supplier", "Rejected",
    ],
    # Alpha (DTC)
    "Alpha (DTC)": [
        "Lead Captured", "Email/Content Nurturing", "Add to Cart/Checkout Started",
        "First Purchase", "Repeat Customer", "Churned/Inactive",
    ],
    # Strategic Sourcing Services — стадии в ТЗ НЕ определены.
    # TODO(logtex): согласовать реальные стадии с заказчиком. Ниже — рабочая заготовка.
    "Strategic Sourcing Services": [
        "Intake", "Scoping", "Proposal", "Engaged", "Delivered", "Closed",
    ],
}

# Значения стандартного справочника источников (дублируют custom `lead_source_channel`,
# чтобы работал и штатный механизм CRM Lead Source).
LEAD_SOURCES = [
    "Referral", "Trade Show", "Website", "Cold Outreach", "LinkedIn", "Outbound AI Call",
]

_STAGE_COLORS = {
    "won": "#2ecc71", "lost": "#e74c3c", "rejected": "#e74c3c",
    "churned/inactive": "#95a5a6",
}


def setup_pipelines():
    """Идемпотентно сидит статусы и источники. Вызывается из install.after_migrate."""
    stages = _ordered_unique_stages()
    _seed_deal_statuses(stages)
    _seed_lead_statuses(stages)
    _seed_lead_sources()


def _ordered_unique_stages():
    seen, ordered = set(), []
    for stage_list in PIPELINES.values():
        for stage in stage_list:
            if stage not in seen:
                seen.add(stage)
                ordered.append(stage)
    return ordered


def _stage_type(stage):
    if stage in WON_STAGES:
        return "Won"
    if stage in EXIT_STAGES:
        return "Lost"
    return "Ongoing"


def _seed_deal_statuses(stages):
    rows = []
    for i, stage in enumerate(stages):
        rows.append({
            "label": stage,
            "color": _STAGE_COLORS.get(stage.lower(), "#7c7bad"),
            "position": i,
            "type": _stage_type(stage),
        })
    _seed_single_column("CRM Deal Status", rows)


def _seed_lead_statuses(stages):
    # Для Lead берём ранние стадии (до перехода в Deal) — как «воронку до сделки».
    early = [
        "New Lead", "Qualified", "Initial Contact", "Lead Captured",
        "Quote/Sample Requested", "Email/Content Nurturing", "Intake", "Scoping",
    ]
    rows = [{"label": s, "position": i} for i, s in enumerate(early)]
    _seed_single_column("CRM Lead Status", rows)


def _seed_lead_sources():
    rows = [{"label": s} for s in LEAD_SOURCES]
    _seed_single_column("CRM Lead Source", rows)


def _seed_single_column(doctype, rows):
    """
    Best-effort сид «однополевого» справочника (статусы/источники).
    Идемпотентно и не фатально: любая проблема логируется, установка не падает.
    """
    if not frappe.db.exists("DocType", doctype):
        frappe.logger("logtex_crm").info(f"{doctype} не найден — пропускаю сид")
        return

    meta = frappe.get_meta(doctype)
    autoname = (meta.autoname or "").strip()
    label_field = None
    if autoname.startswith("field:"):
        label_field = autoname.split(":", 1)[1]
    if not label_field:
        for df in meta.fields:
            if df.fieldtype in ("Data", "Select") and df.reqd:
                label_field = df.fieldname
                break
    if not label_field:
        for df in meta.fields:
            if df.fieldtype == "Data":
                label_field = df.fieldname
                break

    for row in rows:
        label = row["label"]
        try:
            already = False
            if label_field:
                already = bool(frappe.db.exists(doctype, {label_field: label}))
            if not already:
                already = bool(frappe.db.exists(doctype, label))
            if already:
                continue

            doc = frappe.new_doc(doctype)
            if label_field:
                doc.set(label_field, label)
            else:
                doc.name = label
            for key, value in row.items():
                if key == "label":
                    continue
                if not meta.has_field(key):
                    continue
                df = meta.get_field(key)
                # Не пишем невалидные значения Select (напр. hex-цвет, которого нет
                # в списке опций поля color у CRM Deal Status — иначе падает весь insert).
                if df.fieldtype == "Select" and df.options:
                    allowed = [o.strip() for o in df.options.split("\n") if o.strip()]
                    if str(value) not in allowed:
                        continue
                doc.set(key, value)
            doc.insert(ignore_permissions=True, ignore_if_duplicate=True)
        except Exception:
            frappe.log_error(frappe.get_traceback(), f"logtex_crm: сид {doctype} '{label}'")
