# -*- coding: utf-8 -*-
"""Импорт с дублями + привязка контакта к компании + объединение карточек."""
import frappe

R = []


def _r(ok, name, d=""):
    R.append((ok, name, d))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {d}" if d else ""))


def run():
    print("========== ДУБЛИ И ПРИВЯЗКА КОНТАКТОВ ==========")
    created = []
    try:
        frappe.flags.in_import = True

        # 1. Первая компания
        o1 = frappe.new_doc("CRM Organization")
        o1.organization_name = "ZZDUP Trade"
        o1.custom_phone = "+381 60 111 99 01"
        o1.website = "www.zzdup.rs"
        o1.custom_nexosz_project = "Lux-Haba"
        o1.insert(ignore_permissions=True)
        created.append(("CRM Organization", o1.name))
        _r(True, "первая компания создана", o1.name)

        # 2. Точно такая же — раньше роняла импорт
        o2 = frappe.new_doc("CRM Organization")
        o2.organization_name = "ZZDUP Trade"
        o2.custom_phone = "+381 60 111 99 01"
        o2.website = "https://zzdup.rs/"
        o2.custom_nexosz_project = "Lux-Haba"
        o2.insert(ignore_permissions=True)
        created.append(("CRM Organization", o2.name))
        _r(o2.name != o1.name, "дубль ИМПОРТИРОВАЛСЯ, а не отброшен", o2.name)
        _r(bool(o2.get("is_possible_duplicate")), "помечен как возможный дубль",
           f"duplicate_of={o2.get('duplicate_of')}")
        _r(bool(o2.get("duplicate_reason")), "причина указана",
           (o2.get("duplicate_reason") or "")[:80])

        # 3. Контакт привязывается к компании
        c = frappe.new_doc("Contact")
        c.first_name = "ZZDUP Person"
        c.custom_organization = o1.name
        c.insert(ignore_permissions=True)
        created.append(("Contact", c.name))
        d = frappe.db.get_value("Contact", c.name,
                                ["custom_organization", "company_name",
                                 "custom_nexosz_project"], as_dict=True)
        _r(d.custom_organization == o1.name, "контакт привязан к компании (ссылка)",
           str(d.custom_organization))
        _r(d.company_name == o1.name, "текстовое поле компании заполнилось",
           str(d.company_name))
        _r(d.custom_nexosz_project == "Lux-Haba", "проект унаследован от компании",
           str(d.custom_nexosz_project))

        # 4. Объединение карточек
        frappe.flags.in_import = False
        from logtex_crm.api.dedupe import merge_organizations
        moved = merge_organizations(o1.name, [o2.name])
        _r(not frappe.db.exists("CRM Organization", o2.name),
           "дубль удалён после объединения", str(moved))
        _r(frappe.db.exists("CRM Organization", o1.name),
           "основная карточка на месте")
        _r(frappe.db.get_value("Contact", c.name, "custom_organization") == o1.name,
           "контакт остался на основной карточке")
        _r(not frappe.db.get_value("CRM Organization", o1.name, "is_possible_duplicate"),
           "пометка дубля снята с основной")
        created = [x for x in created if x[1] != o2.name]

    except Exception as e:
        _r(False, "прогон", f"{type(e).__name__}: {str(e)[:200]}")
    finally:
        frappe.flags.in_import = False
        for dt, n in reversed(created):
            try:
                frappe.delete_doc(dt, n, force=True, ignore_permissions=True,
                                  delete_permanently=True)
            except Exception:
                pass
        frappe.db.commit()

    bad = [x for x in R if not x[0]]
    print(f"\n========== ИТОГ: {len(R) - len(bad)}/{len(R)} ==========")
    for ok, n, d in bad:
        print(f"  FAIL | {n} | {d}")
