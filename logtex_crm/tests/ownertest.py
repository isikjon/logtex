# -*- coding: utf-8 -*-
"""Назначение ответственного на записи, которые создаёт бот."""
import frappe

R = []


def _r(ok, name, d=""):
    R.append((ok, name, d))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {d}" if d else ""))


def run(manager="nbcorprs@gmail.com"):
    print("========== ОТВЕТСТВЕННЫЙ ЗА ЗАПИСИ БОТА ==========")
    from logtex_crm.api.retell import _process_post_call
    from logtex_crm.api import utils

    settings = frappe.get_single("Logtex CRM Settings")
    before = settings.get("default_manager")
    made = []
    try:
        # 1. настройка не задана — записи остаются на Guest (текущее поведение)
        frappe.db.set_value("Logtex CRM Settings", "Logtex CRM Settings",
                            "default_manager", None, update_modified=False)
        frappe.clear_cache()
        _r(utils.default_manager() is None, "настройка пуста — ответственного нет")

        # 2. задаём ответственного
        frappe.db.set_value("Logtex CRM Settings", "Logtex CRM Settings",
                            "default_manager", manager, update_modified=False)
        frappe.clear_cache()
        _r(utils.default_manager() == manager, "настройка читается", str(utils.default_manager()))

        call = {
            "call_id": "zzown_1", "agent_id": "a", "direction": "inbound",
            "from_number": "+381600001122", "to_number": "+48222662063",
            "transcript": "User: hello, I am Petar", "duration_ms": 45000,
            "call_analysis": {
                "call_summary": "Новый контакт.",
                "custom_analysis_data": {
                    "caller_name": "Petar", "contact_email": "petar@zzown.rs",
                    "interest_level": "high", "call_outcome": "Lead captured",
                    "product_request": "5 тонн малины",
                },
            },
        }
        _process_post_call(call)

        lead = frappe.db.get_value("CRM Lead", {"retell_call_id": "zzown_1"},
                                   ["name", "owner", "lead_owner", "responsible_manager"],
                                   as_dict=True)
        if lead:
            made.append(("CRM Lead", lead.name))
            _r(lead.owner == manager, "владелец лида не Guest", str(lead.owner))
            _r(lead.lead_owner == manager, "Lead Owner назначен", str(lead.lead_owner))
            _r(lead.responsible_manager == manager, "ответственный назначен",
               str(lead.responsible_manager))
        else:
            _r(False, "лид создан", "НЕТ")

        qr = frappe.get_all("Quote Request",
                            filters={"source_retell_call_id": "zzown_1"},
                            fields=["name", "responsible_manager"])
        if qr:
            made.append(("Quote Request", qr[0].name))
            _r(qr[0].responsible_manager == manager, "ответственный за запрос назначен",
               str(qr[0].responsible_manager))
        else:
            _r(False, "запрос создан", "НЕТ")

        for l in frappe.get_all("CRM Call Log", filters={"retell_call_id": "zzown_1"},
                                pluck="name"):
            made.append(("CRM Call Log", l))
            n = frappe.db.get_value("CRM Call Log", l, "note")
            if n:
                made.append(("FCRM Note", n))
        for t in frappe.get_all("ToDo", filters={"reference_name": lead.name},
                                pluck="name") if lead else []:
            made.append(("ToDo", t))
    except Exception as e:
        _r(False, "прогон", f"{type(e).__name__}: {str(e)[:200]}")
    finally:
        for dt, n in reversed(made):
            try:
                frappe.delete_doc(dt, n, force=True, ignore_permissions=True,
                                  delete_permanently=True)
            except Exception:
                pass
        # возвращаем настройку как была
        frappe.db.set_value("Logtex CRM Settings", "Logtex CRM Settings",
                            "default_manager", before, update_modified=False)
        frappe.db.commit()
        frappe.clear_cache()
        print(f"  настройка возвращена в исходное: {before or 'пусто'}")

    bad = [x for x in R if not x[0]]
    print(f"\n========== ИТОГ: {len(R) - len(bad)}/{len(R)} ==========")
    for ok, n, d in bad:
        print(f"  FAIL | {n} | {d}")
