# -*- coding: utf-8 -*-
"""Привести подписи наших полей к английским — как в остальном интерфейсе CRM."""
import frappe

# fieldname -> английская подпись (значения данных НЕ трогаем, только названия полей)
LABELS = {
    "logtex_profile_sb": "Profile",
    "logtex_geo_sb": "Geo & Contacts",
    "bot_review_sb": "Bot Data (for review)",
    "pipeline_exit_reason": "Exit Reason",
    "is_possible_duplicate": "Possible Duplicate",
    "duplicate_of": "Duplicate Of",
    "duplicate_reason": "Duplicate Reason",
    "custom_organization": "Organization Name",
}
DESCRIPTIONS = {
    "is_possible_duplicate": "Set automatically: name, phone, website or email matched",
    "duplicate_of": "Primary record to merge with",
    "duplicate_reason": "Why it was flagged",
    "custom_organization": "Organization this contact belongs to",
}


def run():
    changed = []
    for cf in frappe.get_all("Custom Field", fields=["name", "dt", "fieldname", "label"]):
        new = LABELS.get(cf.fieldname)
        if not new or cf.label == new:
            continue
        payload = {"label": new}
        if cf.fieldname in DESCRIPTIONS:
            payload["description"] = DESCRIPTIONS[cf.fieldname]
        frappe.db.set_value("Custom Field", cf.name, payload, update_modified=False)
        changed.append(f"{cf.dt}.{cf.fieldname}: {cf.label} -> {new}")
    # заставим клиент перезабрать формы
    for dt in ("CRM Lead", "CRM Deal", "CRM Organization", "Contact"):
        frappe.db.set_value("DocType", dt, "modified", frappe.utils.now(),
                            update_modified=False)
    frappe.db.commit()
    frappe.clear_cache()
    print(f"  переименовано полей: {len(changed)}")
    for c in changed:
        print(f"    {c}")
    return changed


def check_remaining():
    rows = frappe.db.sql("""SELECT dt, fieldname, label FROM `tabCustom Field`
                             WHERE label REGEXP '[А-Яа-я]'""", as_dict=True)
    if rows:
        print("  остались русские подписи:")
        for r in rows:
            print(f"    {r.dt}.{r.fieldname} -> {r.label}")
    else:
        print("  русских подписей у полей не осталось")
