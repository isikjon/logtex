# -*- coding: utf-8 -*-
import frappe


def check():
    print("=== звонки без привязки к карточке ===")
    linked = set(frappe.get_all("Dynamic Link",
                                filters={"parenttype": "CRM Call Log"}, pluck="parent"))
    for l in frappe.get_all("CRM Call Log",
                            fields=["name", "from", "to", "type", "telephony_medium",
                                    "reference_doctype", "reference_docname", "creation"],
                            order_by="creation desc"):
        if l.name in linked:
            continue
        ext = l.get("from") if l.type == "Incoming" else l.get("to")
        from logtex_crm.api import utils
        party = utils.find_party_by_phone(ext)
        print(f"  {l.name} | {l.type} | внешний={ext} | medium={l.telephony_medium} "
              f"| ref={l.reference_doctype}:{l.reference_docname} "
              f"| поиск сейчас находит: {party.get('primary_name') or 'НИЧЕГО'}")

    print("=== звонки без записи (по источникам) ===")
    rows = frappe.get_all("CRM Call Log",
                          filters={"recording_url": ["in", ["", None]]},
                          fields=["name", "telephony_medium", "type", "duration"])
    by = {}
    for r in rows:
        by[r.telephony_medium or "?"] = by.get(r.telephony_medium or "?", 0) + 1
    print(f"  {by}")
    print("  (для Zadarma запись подтягивается отдельным событием NOTIFY_RECORD)")


def relink():
    """Досвязать звонки, для которых карточка теперь находится (после фикса поиска)."""
    from logtex_crm.api import utils
    linked = set(frappe.get_all("Dynamic Link",
                                filters={"parenttype": "CRM Call Log"}, pluck="parent"))
    fixed = 0
    for l in frappe.get_all("CRM Call Log",
                            fields=["name", "from", "to", "type"]):
        if l.name in linked:
            continue
        ext = l.get("from") if l.type == "Incoming" else l.get("to")
        if not ext:
            continue
        party = utils.find_party_by_phone(ext)
        dt, dn = party.get("primary_dt"), party.get("primary_name")
        if not (dt and dn):
            continue
        doc = frappe.get_doc("CRM Call Log", l.name)
        doc.append("links", {"link_doctype": dt, "link_name": dn})
        if not doc.get("reference_docname"):
            doc.reference_doctype, doc.reference_docname = dt, dn
        doc.flags.ignore_mandatory = True
        doc.save(ignore_permissions=True)
        fixed += 1
    frappe.db.commit()
    print(f"  досвязано звонков: {fixed}")
