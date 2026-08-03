# -*- coding: utf-8 -*-
"""Проверка, что формы и панели реально отдаются фронту (без TypeError)."""
import frappe

R = []


def _r(ok, name, d=""):
    R.append((ok, name, d))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {d}" if d else ""))


def run():
    print("========== ФОРМЫ И ПАНЕЛИ ==========")
    from crm.fcrm.doctype.crm_fields_layout.crm_fields_layout import get_fields_layout
    targets = ["CRM Lead", "CRM Deal", "CRM Organization", "Contact",
               "CRM Task", "FCRM Note", "CRM Call Log"]
    types = ["Quick Entry", "Side Panel", "Data Fields", "Required Fields"]
    for dt in targets:
        for tp in types:
            try:
                res = get_fields_layout(doctype=dt, type=tp)
                n = 0
                if isinstance(res, list):
                    for tab in res:
                        for s in (tab.get("sections") or []):
                            for c in (s.get("columns") or []):
                                n += len(c.get("fields") or [])
                _r(True, f"{dt} / {tp}", f"полей {n}")
            except Exception as e:
                _r(False, f"{dt} / {tp}", f"{type(e).__name__}: {str(e)[:110]}")

    # боковая панель карточки (другой эндпоинт, тоже читает раскладку)
    try:
        from crm.api.doc import get_sidebar_fields
        for dt, sample in [("CRM Lead", None), ("CRM Deal", None)]:
            names = frappe.get_all(dt, pluck="name", limit=1)
            if not names:
                continue
            get_sidebar_fields(dt, names[0])
            _r(True, f"боковая панель {dt}", "открывается")
    except ImportError:
        pass
    except Exception as e:
        _r(False, "боковая панель", f"{type(e).__name__}: {str(e)[:110]}")

    bad = [x for x in R if not x[0]]
    print(f"\n========== ИТОГ: {len(R) - len(bad)}/{len(R)} ==========")
    for ok, n, d in bad:
        print(f"  FAIL | {n} | {d}")
