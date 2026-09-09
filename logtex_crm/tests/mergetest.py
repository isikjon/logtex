# -*- coding: utf-8 -*-
"""Поиск кандидатов на объединение и само объединение."""
import frappe

R = []


def _r(ok, name, d=""):
    R.append((ok, name, d))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {d}" if d else ""))


def candidates():
    """Что предложит кнопка на реальных карточках заказчика."""
    from logtex_crm.api.dedupe import find_duplicate_candidates
    print("=== кандидаты на объединение (боевые данные) ===")
    for org in frappe.get_all("CRM Organization", pluck="name"):
        rows = find_duplicate_candidates(org)
        if rows:
            print(f"  {org}:")
            for r in rows:
                print(f"      + {r['name']} — {r['reason'][:80]}")


def run():
    print("========== ОБЪЕДИНЕНИЕ ДУБЛЕЙ ==========")
    from logtex_crm.api.dedupe import find_duplicate_candidates, merge_organizations
    made = []
    try:
        a = frappe.new_doc("CRM Organization")
        a.organization_name = "ZZMRG Main"
        a.custom_phone = "+381601234500"
        a.website = "www.zzmrg.rs"
        a.custom_nexosz_project = "Lux-Haba"
        a.insert(ignore_permissions=True)
        made.append(("CRM Organization", a.name))

        b = frappe.new_doc("CRM Organization")
        b.organization_name = "ZZMRG Copy"
        b.custom_phone = "+381 60 123 45 00"          # тот же номер иначе записан
        b.website = "https://zzmrg.rs/"               # тот же сайт иначе записан
        b.custom_nexosz_project = "Lux-Haba"
        b.linkedin = "linkedin.com/zzmrg"              # поле, пустое у основной
        b.insert(ignore_permissions=True)
        made.append(("CRM Organization", b.name))

        c = frappe.new_doc("Contact")
        c.first_name = "ZZMRG Person"
        c.custom_organization = b.name
        c.insert(ignore_permissions=True)
        made.append(("Contact", c.name))

        cands = find_duplicate_candidates(a.name)
        names = [x["name"] for x in cands]
        _r(b.name in names, "кнопка находит дубль", str(names))
        _r(bool(cands and cands[0].get("reason")), "показана причина",
           cands[0]["reason"][:60] if cands else "")

        res = merge_organizations(a.name, [b.name])
        _r(not frappe.db.exists("CRM Organization", b.name), "дубль удалён", str(res))
        _r(frappe.db.exists("CRM Organization", a.name), "основная осталась")
        _r(frappe.db.get_value("Contact", c.name, "custom_organization") == a.name,
           "контакт переехал на основную",
           str(frappe.db.get_value("Contact", c.name, "custom_organization")))
        _r(frappe.db.get_value("CRM Organization", a.name, "linkedin")
           == "linkedin.com/zzmrg", "пустое поле дозаполнилось из дубля",
           str(frappe.db.get_value("CRM Organization", a.name, "linkedin")))
        made = [x for x in made if x[1] != b.name]
    except Exception as e:
        _r(False, "прогон", f"{type(e).__name__}: {str(e)[:200]}")
    finally:
        for dt, n in reversed(made):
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
