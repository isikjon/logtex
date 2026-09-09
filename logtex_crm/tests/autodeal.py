# -*- coding: utf-8 -*-
"""Сделка создаётся автоматически при запросе на товар."""
import frappe

R = []


def _r(ok, name, d=""):
    R.append((ok, name, d))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {d}" if d else ""))


def run():
    print("========== СДЕЛКА ИЗ ЗАПРОСА ==========")
    from logtex_crm.api.retell import _process_post_call
    made = []
    try:
        org = frappe.new_doc("CRM Organization")
        org.organization_name = "ZZAD Company"
        org.custom_phone = "+381605554433"
        org.custom_nexosz_project = "Lux-Haba"
        org.responsible_manager = "Administrator"
        org.insert(ignore_permissions=True)
        made.append(("CRM Organization", org.name))

        deals_before = frappe.db.count("CRM Deal")

        call = {
            "call_id": "zzad_1", "agent_id": "a", "direction": "outbound",
            "call_status": "ended", "disconnection_reason": "user_hangup",
            "from_number": "+48222662063", "to_number": "+381605554433",
            "transcript": "User: need 5 tons cherries", "duration_ms": 80000,
            "call_analysis": {
                "call_summary": "Запрос на вишню.",
                "custom_analysis_data": {
                    "caller_name": "Petra", "contact_email": "petra@zzad.rs",
                    "interest_level": "high", "call_outcome": "Hot Request",
                    "product_request": "5 тонн замороженной вишни",
                },
            },
        }
        _process_post_call(call)

        qr = frappe.get_all("Quote Request", filters={"source_retell_call_id": "zzad_1"},
                            fields=["name", "converted_deal", "status"])
        _r(bool(qr), "запрос создан", qr[0].name if qr else "НЕТ")
        if qr:
            made.append(("Quote Request", qr[0].name))
            _r(bool(qr[0].converted_deal), "СДЕЛКА СОЗДАНА АВТОМАТИЧЕСКИ",
               str(qr[0].converted_deal))
            if qr[0].converted_deal:
                d = frappe.db.get_value(
                    "CRM Deal", qr[0].converted_deal,
                    ["organization", "custom_nexosz_project", "interest_summary",
                     "interest_level", "call_outcome", "status", "pipeline",
                     "responsible_manager"], as_dict=True)
                made.append(("CRM Deal", qr[0].converted_deal))
                _r(d.organization == org.name, "компания в сделке", str(d.organization))
                _r(d.custom_nexosz_project == "Lux-Haba", "проект в сделке",
                   str(d.custom_nexosz_project))
                _r("вишни" in (d.interest_summary or ""), "что просят — в сделке",
                   str(d.interest_summary))
                _r(d.interest_level == "High", "интерес", str(d.interest_level))
                _r(d.call_outcome == "Hot Request", "итог звонка", str(d.call_outcome))
                _r(bool(d.status), "статус сделки", str(d.status))
                _r(d.responsible_manager == "Administrator", "ответственный",
                   str(d.responsible_manager))
        _r(frappe.db.count("CRM Deal") == deals_before + 1,
           "создана ровно одна сделка",
           f"было {deals_before}, стало {frappe.db.count('CRM Deal')}")

        # недозвон не должен ничего создавать
        leads_before = frappe.db.count("CRM Lead")
        _process_post_call({
            "call_id": "zzad_2", "agent_id": "a", "direction": "outbound",
            "call_status": "not_connected", "disconnection_reason": "dial_busy",
            "from_number": "+48222662063", "to_number": "+381600009999",
            "call_analysis": {},
        })
        _r(frappe.db.count("CRM Lead") == leads_before,
           "недозвон НЕ создал лид", f"лидов было {leads_before}, стало {frappe.db.count('CRM Lead')}")
        log = frappe.db.get_value("CRM Call Log", {"retell_call_id": "zzad_2"},
                                  ["name", "call_end_reason", "session_outcome", "status"],
                                  as_dict=True)
        if log:
            made.append(("CRM Call Log", log.name))
            _r(log.call_end_reason == "Занято", "причина записана", str(log.call_end_reason))
            _r(log.session_outcome == "Не дозвонились", "итог сессии записан",
               str(log.session_outcome))
        else:
            _r(False, "звонок-недозвон в журнале", "НЕТ")

        for l in frappe.get_all("CRM Call Log", filters={"retell_call_id": "zzad_1"},
                                pluck="name"):
            made.append(("CRM Call Log", l))
            n = frappe.db.get_value("CRM Call Log", l, "note")
            if n:
                made.append(("FCRM Note", n))
        for t in frappe.get_all("ToDo", filters={"reference_name": org.name}, pluck="name"):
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
        frappe.db.commit()

    bad = [x for x in R if not x[0]]
    print(f"\n========== ИТОГ: {len(R) - len(bad)}/{len(R)} ==========")
    for ok, n, d in bad:
        print(f"  FAIL | {n} | {d}")
