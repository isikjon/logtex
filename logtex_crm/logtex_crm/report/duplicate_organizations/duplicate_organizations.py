# -*- coding: utf-8 -*-
"""
Отчёт «Duplicate Organizations» — показывает организации-дубли списком.

Полезно при импорте из Excel: сразу видно, какие компании совпадают по сайту,
телефону или email, даже если названия у них разные (Dawtona / Dawtona PL / ...).
Сравнение умное: сайт без http/www/слэша, телефон по последним цифрам, email без
регистра. Дубли сгруппированы — записи одной группы это один и тот же контрагент.
"""

from collections import defaultdict

import frappe

from logtex_crm.api.dedupe import _normalize

# поле -> (человекочитаемая метка, тип нормализации)
FIELDS = [
    ("website", "Сайт", "website"),
    ("custom_phone", "Телефон", "phone"),
    ("mobile_phone", "Телефон", "phone"),
    ("custom_email", "Email", "email"),
]


def execute(filters=None):
    meta = frappe.get_meta("CRM Organization")
    fetch = ["name", "organization_name"]
    for f in ("custom_nexosz_project", "website", "custom_phone",
              "mobile_phone", "custom_email"):
        if meta.has_field(f):
            fetch.append(f)

    orgs = frappe.get_all("CRM Organization", fields=fetch, limit_page_length=0)
    detail = {o.name: o for o in orgs}

    # ключ (тип, нормализованное значение) -> список организаций
    buckets = defaultdict(list)
    for o in orgs:
        for field, label, kind in FIELDS:
            raw = (o.get(field) or "").strip()
            if not raw:
                continue
            norm = _normalize(raw, kind)
            if norm:
                buckets[(label, norm)].append(o.name)

    data, gid = [], 0
    for (label, norm), names in sorted(buckets.items()):
        uniq = list(dict.fromkeys(names))
        if len(uniq) < 2:
            continue
        gid += 1
        for nm in uniq:
            o = detail[nm]
            data.append({
                "group": gid,
                "match_by": label,
                "match_value": norm,
                "organization": nm,
                "org_name": o.get("organization_name"),
                "project": o.get("custom_nexosz_project"),
                "website": o.get("website"),
                "phone": o.get("custom_phone") or o.get("mobile_phone"),
                "email": o.get("custom_email"),
            })

    columns = [
        {"label": "Группа", "fieldname": "group", "fieldtype": "Int", "width": 70},
        {"label": "Совпадение по", "fieldname": "match_by", "fieldtype": "Data", "width": 120},
        {"label": "Значение", "fieldname": "match_value", "fieldtype": "Data", "width": 200},
        {"label": "Организация", "fieldname": "organization", "fieldtype": "Link",
         "options": "CRM Organization", "width": 180},
        {"label": "Название", "fieldname": "org_name", "fieldtype": "Data", "width": 180},
        {"label": "Проект", "fieldname": "project", "fieldtype": "Data", "width": 110},
        {"label": "Сайт", "fieldname": "website", "fieldtype": "Data", "width": 180},
        {"label": "Телефон", "fieldname": "phone", "fieldtype": "Data", "width": 140},
        {"label": "Email", "fieldname": "email", "fieldtype": "Data", "width": 180},
    ]
    return columns, data
