# -*- coding: utf-8 -*-
"""Заказчик правит привязку стадии к пайплайну — фильтр статусов пересобирается."""
import json

import frappe

R = []


def _r(ok, name, d=""):
    R.append((ok, name, d))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {d}" if d else ""))


def _script_map():
    s = frappe.db.get_value("CRM Form Script",
                            "Logtex — статусы по пайплайну", "script") or ""
    start = s.find("{")
    end = s.rfind("}", 0, s.find("class "))
    try:
        return json.loads(s[start:end + 1])
    except Exception:
        return {}


def run():
    print("========== РЕДАКТИРОВАНИЕ ПАЙПЛАЙНОВ ==========")
    made = []
    try:
        meta = frappe.get_meta("CRM Deal Status")
        df = meta.get_field("pipeline")
        _r(df and not df.read_only, "поле Pipeline редактируемое",
           f"read_only={getattr(df, 'read_only', '?')}")

        st = frappe.new_doc("CRM Deal Status")
        st.deal_status = "ZZPIPE Stage"
        st.position = 99
        st.type = "Ongoing"
        st.color = "gray"
        st.pipeline = "Strategic Sourcing Services"
        st.insert(ignore_permissions=True)
        made.append(st.name)

        m = _script_map()
        stages = m.get("Strategic Sourcing Services") or []
        _r("ZZPIPE Stage" in stages,
           "новая стадия попала в фильтр пайплайна", str(stages[-3:]))

        # переносим стадию в другой пайплайн — фильтр должен обновиться сам
        doc = frappe.get_doc("CRM Deal Status", st.name)
        doc.pipeline = "Alpha (DTC)"
        doc.save(ignore_permissions=True)
        m = _script_map()
        _r("ZZPIPE Stage" in (m.get("Alpha (DTC)") or []),
           "перенос в другой пайплайн подхватился",
           str((m.get("Alpha (DTC)") or [])[-3:]))
        _r("ZZPIPE Stage" not in (m.get("Strategic Sourcing Services") or []),
           "из прежнего пайплайна убралась")

        # стадия сразу в двух пайплайнах
        doc.pipeline = "Alpha (DTC), Sales (AMWALS)"
        doc.save(ignore_permissions=True)
        m = _script_map()
        _r("ZZPIPE Stage" in (m.get("Sales (AMWALS)") or [])
           and "ZZPIPE Stage" in (m.get("Alpha (DTC)") or []),
           "стадия в двух пайплайнах сразу")
    except Exception as e:
        _r(False, "прогон", f"{type(e).__name__}: {str(e)[:200]}")
    finally:
        for n in made:
            try:
                frappe.delete_doc("CRM Deal Status", n, force=True,
                                  ignore_permissions=True, delete_permanently=True)
            except Exception:
                pass
        frappe.db.commit()

    bad = [x for x in R if not x[0]]
    print(f"\n========== ИТОГ: {len(R) - len(bad)}/{len(R)} ==========")
    for ok, n, d in bad:
        print(f"  FAIL | {n} | {d}")
