# -*- coding: utf-8 -*-
"""Сбор номеров действительно берёт данные из выбранного источника."""
import frappe

R = []


def _r(ok, name, d=""):
    R.append((ok, name, d))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {d}" if d else ""))


def run(project="Lux-Haba"):
    print("========== ИСТОЧНИК СБОРА НОМЕРОВ ==========")
    from logtex_crm.logtex_crm.doctype.call_campaign.call_campaign import (
        populate_from_filter)
    made = []
    try:
        for source in ("Contact", "CRM Organization", "CRM Lead", "CRM Deal"):
            c = frappe.new_doc("Call Campaign")
            c.campaign_name = f"ZZSRC {source}"
            c.from_number = "+48222662063"
            c.flags.ignore_mandatory = True
            c.insert(ignore_permissions=True)
            made.append(c.name)

            res = populate_from_filter(c.name, source, project=project)
            doc = frappe.get_doc("Call Campaign", c.name)
            kinds = {r.reference_doctype for r in (doc.leads or [])}
            _r(res["added"] > 0, f"{source}: номера собраны", f"{res['added']} шт")
            _r(kinds == {source} or not kinds,
               f"{source}: взяты именно из этого источника", str(kinds))
            for r in (doc.leads or [])[:3]:
                print(f"      {r.phone} — {r.lead_name} ({r.reference_docname})")
    except Exception as e:
        _r(False, "прогон", f"{type(e).__name__}: {str(e)[:200]}")
    finally:
        for n in made:
            try:
                frappe.delete_doc("Call Campaign", n, force=True,
                                  ignore_permissions=True, delete_permanently=True)
            except Exception:
                pass
        frappe.db.commit()

    bad = [x for x in R if not x[0]]
    print(f"\n========== ИТОГ: {len(R) - len(bad)}/{len(R)} ==========")
    for ok, n, d in bad:
        print(f"  FAIL | {n} | {d}")
