# -*- coding: utf-8 -*-
"""Запрос на товар при повторном звонке в компанию из базы."""
import frappe

R = []


def _r(ok, name, d=""):
    R.append((ok, name, d))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {d}" if d else ""))


def run():
    print("========== QUOTE REQUEST ПРИ ПОВТОРНОМ ЗВОНКЕ ==========")
    from logtex_crm.api.retell import _process_post_call
    made = []
    try:
        org = frappe.new_doc("CRM Organization")
        org.organization_name = "ZZQR Company"
        org.custom_phone = "+381607778899"
        org.custom_nexosz_project = "Lux-Haba"
        org.responsible_manager = "Administrator"
        org.insert(ignore_permissions=True)
        made.append(("CRM Organization", org.name))

        call = {
            "call_id": "zzqr_1", "agent_id": "a", "direction": "outbound",
            "from_number": "+48222662063", "to_number": "+381607778899",
            "transcript": "User: we need 10 tons blueberries", "duration_ms": 70000,
            "call_analysis": {
                "call_summary": "Запрос на чернику.",
                "custom_analysis_data": {
                    "caller_name": "Nina", "contact_email": "nina@zzqr.rs",
                    "interest_level": "high", "call_outcome": "Hot Request",
                    "product_request": "10 тонн замороженной черники",
                },
            },
        }
        _process_post_call(call)

        rows = frappe.get_all("Quote Request",
                              filters={"source_retell_call_id": "zzqr_1"},
                              fields=["name", "organization", "contact", "project",
                                      "responsible_manager", "requested_product_text",
                                      "source_call", "status"])
        _r(bool(rows), "запрос создан", rows[0].name if rows else "НЕТ")
        if rows:
            q = rows[0]
            made.append(("Quote Request", q.name))
            _r(q.organization == org.name, "привязан к карточке компании",
               str(q.organization))
            _r(q.project == "Lux-Haba", "проект проставлен", str(q.project))
            _r(q.responsible_manager == "Administrator", "ответственный проставлен",
               str(q.responsible_manager))
            _r(bool(q.source_call), "ссылка на звонок есть", str(q.source_call))
            _r("черники" in (q.requested_product_text or ""), "товар записан",
               str(q.requested_product_text))
            # при включённом автосоздании статус сразу становится «Конвертирован в Deal»
            _r(q.status in ("Новый запрос", "Конвертирован в Deal"),
               "статус выставлен", str(q.status))

        # виден ли запрос с карточки компании (раздел Connections)
        hooks = frappe.get_hooks("override_doctype_dashboards") or {}
        _r("CRM Organization" in hooks, "раздел Connections подключён к компании",
           str(hooks.get("CRM Organization")))
        from logtex_crm.api.dashboards import organization_dashboard
        cfg = organization_dashboard()
        items = [i for t in cfg.get("transactions", []) for i in t.get("items", [])]
        _r("Quote Request" in items, "в разделе перечислены запросы", str(items))
        # именно так панель ищет связанные записи
        linked = frappe.get_all("Quote Request",
                                filters={cfg["fieldname"]: org.name}, pluck="name")
        _r(bool(linked), "запрос находится по связи с карточкой компании", str(linked))

        for l in frappe.get_all("CRM Call Log", filters={"retell_call_id": "zzqr_1"},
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
