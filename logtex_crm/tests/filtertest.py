# -*- coding: utf-8 -*-
"""Проверка всех фильтров сбора номеров в обзвон."""
import frappe
from logtex_crm.logtex_crm.doctype.call_campaign.call_campaign import populate_from_filter

R = []


def _r(ok, name, d=""):
    R.append((ok, name, d))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {d}" if d else ""))


def _campaign():
    c = frappe.new_doc("Call Campaign")
    c.campaign_name = "ZZFILTER"
    c.from_number = "+48222662063"
    c.flags.ignore_mandatory = True
    c.insert(ignore_permissions=True)
    return c.name


def run():
    print("========== ФИЛЬТРЫ СБОРА НОМЕРОВ ==========")
    made = []
    try:
        # источники
        for src in ("CRM Organization", "CRM Lead", "CRM Deal", "Contact"):
            name = _campaign()
            made.append(name)
            try:
                res = populate_from_filter(name, src)
                _r(True, f"источник {src}", f"собрано {res['added']}")
            except Exception as e:
                _r(False, f"источник {src}", f"{type(e).__name__}: {str(e)[:120]}")

        # каждый фильтр по отдельности
        cases = [
            ("страна Serbia", {"country": "Serbia"}, None),
            ("страна Poland", {"country": "Poland"}, None),
            ("тип Supplier", {"counterparty_type": "Supplier"}, None),
            ("сфера Manufacturer", {"business_field": "Manufacturer"}, None),
            ("товар Berries", {"product_category": "Berries"}, None),
            ("статус New Lead", {"account_status": "New Lead"}, None),
            ("проект Lux-Haba", {"project": "Lux-Haba"}, None),
            ("отрасль", {"industry": "Food Manufacturer"}, None),
            ("страна+тип вместе", {"country": "Serbia", "counterparty_type": "Supplier"}, None),
        ]
        for label, kwargs, expect in cases:
            name = _campaign()
            made.append(name)
            try:
                res = populate_from_filter(name, "CRM Organization", **kwargs)
                ok = True if expect is None else (res["added"] == expect)
                _r(ok, f"фильтр: {label}", f"собрано {res['added']}"
                   + (f" (ожидали {expect})" if expect is not None else ""))
            except Exception as e:
                _r(False, f"фильтр: {label}", f"{type(e).__name__}: {str(e)[:120]}")

        # выбор конкретных записей
        orgs = frappe.get_all("CRM Organization",
                              filters={"custom_phone": ["not in", ["", None]]},
                              pluck="name", limit=2)
        if orgs:
            name = _campaign()
            made.append(name)
            res = populate_from_filter(name, "CRM Organization", names=orgs)
            _r(res["added"] == len(orgs), "выбор конкретных компаний (галочками)",
               f"выбрано {len(orgs)}, собрано {res['added']}")
    except Exception as e:
        _r(False, "прогон", f"{type(e).__name__}: {str(e)[:180]}")
    finally:
        for n in made:
            try:
                frappe.delete_doc("Call Campaign", n, force=True, ignore_permissions=True,
                                  delete_permanently=True)
            except Exception:
                pass
        frappe.db.commit()

    bad = [x for x in R if not x[0]]
    print(f"\n========== ИТОГ: {len(R) - len(bad)}/{len(R)} ==========")
    for ok, n, d in bad:
        print(f"  FAIL | {n} | {d}")
