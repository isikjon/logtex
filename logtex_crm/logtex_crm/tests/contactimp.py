# -*- coding: utf-8 -*-
"""Импорт контактов: email/телефон из плоских колонок + разное написание компании."""
import frappe

R = []


def _r(ok, name, d=""):
    R.append((ok, name, d))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {d}" if d else ""))


def run():
    print("========== ИМПОРТ КОНТАКТОВ ==========")
    made = []
    try:
        frappe.flags.in_import = True

        # как приходит строка из файла: плоские колонки Email/Phone/Organization
        c = frappe.new_doc("Contact")
        c.first_name = "ZZIMP Marko"
        c.email_id = "marko@zzimp.rs"          # плоская колонка Email
        c.mobile_no = "+381 60 555 44 33"      # плоская колонка Phone
        c.company_name = "Jugprom"
        c.insert(ignore_permissions=True)
        made.append(("Contact", c.name))

        d = frappe.db.get_value("Contact", c.name,
                                ["email_id", "mobile_no", "custom_organization",
                                 "custom_nexosz_project"], as_dict=True)
        _r(d.email_id == "marko@zzimp.rs", "email сохранился", str(d.email_id))
        _r(bool(d.mobile_no), "телефон сохранился", str(d.mobile_no))

        emails = frappe.get_all("Contact Email", filters={"parent": c.name},
                                pluck="email_id")
        phones = frappe.get_all("Contact Phone", filters={"parent": c.name}, pluck="phone")
        _r(bool(emails), "email лёг в дочернюю таблицу", str(emails))
        _r(bool(phones), "телефон лёг в дочернюю таблицу", str(phones))
        _r(d.custom_organization == "Jugprom", "контакт привязан к компании",
           str(d.custom_organization))
        _r(d.custom_nexosz_project == "Lux-Haba", "проект унаследован",
           str(d.custom_nexosz_project))

        # разное написание названия компании
        from logtex_crm.api.dedupe import resolve_organization
        for written, expect in [
            ("Laki d.o.o.", "Laki d.o.o."),
            ("LAKI DOO", "Laki d.o.o."),
            ("laki  d.o.o", "Laki d.o.o."),
            ("Jugprom", "Jugprom"),
            ("JUGPROM", "Jugprom"),
            ("Master Fruits", "Master Fruits"),
            ("master fruits", "Master Fruits"),
            ("Нет такой компании", None),
        ]:
            got = resolve_organization(written)
            _r(got == expect, f"написание «{written}»",
               f"-> {got or 'не найдено'}" + (f" (ждали {expect})" if got != expect else ""))

        # контакт с «кривым» написанием компании тоже привязывается
        c2 = frappe.new_doc("Contact")
        c2.first_name = "ZZIMP Vesna"
        c2.company_name = "LAKI DOO"
        c2.email_id = "vesna@zzimp.rs"
        c2.insert(ignore_permissions=True)
        made.append(("Contact", c2.name))
        _r(frappe.db.get_value("Contact", c2.name, "custom_organization") == "Laki d.o.o.",
           "контакт с иным написанием привязан к нужной компании",
           str(frappe.db.get_value("Contact", c2.name, "custom_organization")))

    except Exception as e:
        _r(False, "прогон", f"{type(e).__name__}: {str(e)[:200]}")
    finally:
        frappe.flags.in_import = False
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
