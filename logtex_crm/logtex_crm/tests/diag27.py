# -*- coding: utf-8 -*-
import json
import frappe


def imports():
    print("=== что реально импортировалось ===")
    di = frappe.get_all("Data Import", filters={"reference_doctype": "CRM Organization"},
                        fields=["name", "status", "payload_count"],
                        order_by="creation desc", limit=1)
    if not di:
        print("  импортов нет")
        return
    d = frappe.get_doc("Data Import", di[0].name)
    print(f"  {d.name}: status={d.status}")
    logs = frappe.get_all("Data Import Log", filters={"data_import": d.name},
                          fields=["success", "row_indexes", "messages", "docname"],
                          order_by="creation")
    ok = sum(1 for l in logs if l.success)
    print(f"  строк: всего {len(logs)}, успешно {ok}, с ошибкой {len(logs) - ok}")
    for l in logs:
        if l.success:
            print(f"    OK  {l.row_indexes} -> {l.docname}")
        else:
            try:
                msgs = json.loads(l.messages or "[]")
                txt = "; ".join(m.get("message", "")[:150] for m in msgs)
            except Exception:
                txt = str(l.messages)[:150]
            print(f"    ERR {l.row_indexes}: {txt}")
    print(f"  организаций в базе сейчас: {frappe.db.count('CRM Organization')}")


def import_flag():
    """Проверяем, что дедуп НЕ блокирует импорт (флаг in_import виден)."""
    print("=== флаг импорта в дедупе ===")
    import inspect
    from logtex_crm.api import dedupe
    src = inspect.getsource(dedupe.validate_duplicates)
    print("  проверка in_import в коде:", "in_import" in src)
    # эмулируем импорт: должен пройти без throw
    frappe.flags.in_import = True
    try:
        d = frappe.new_doc("CRM Organization")
        d.organization_name = "Planter LLC"      # заведомо дубль
        d.custom_nexosz_project = "Lux-Haba"
        d.insert(ignore_permissions=True)
        print(f"  дубль при импорте: ПРОШЁЛ -> {d.name}")
        frappe.delete_doc("CRM Organization", d.name, force=True, ignore_permissions=True)
    except Exception as e:
        print(f"  дубль при импорте: ЗАБЛОКИРОВАН -> {type(e).__name__}: {str(e)[:160]}")
    finally:
        frappe.flags.in_import = False
        frappe.db.commit()


def calls():
    print("=== короткие входящие: причина обрыва (из Retell) ===")
    from logtex_crm.api.retell import _retell_api
    ids = frappe.get_all("CRM Call Log",
                         filters={"telephony_medium": "Retell", "type": "Incoming"},
                         fields=["name", "retell_call_id", "duration", "creation"],
                         order_by="creation desc", limit=4)
    for c in ids:
        if not c.retell_call_id:
            continue
        try:
            r = _retell_api("GET", "/v2/get-call/" + c.retell_call_id)
            print(f"  {c.retell_call_id} dur={c.duration}s")
            print(f"    disconnection_reason = {r.get('disconnection_reason')}")
            print(f"    call_status           = {r.get('call_status')}")
            ts = (r.get("transcript") or "").replace("\n", " | ")[:200]
            print(f"    transcript            = {ts}")
        except Exception as e:
            print(f"  {c.retell_call_id}: ошибка запроса {str(e)[:100]}")


def retell_account():
    print("=== состояние аккаунта Retell ===")
    from logtex_crm.api.retell import _retell_api, list_phone_numbers
    for path, call in [("/get-concurrency", lambda: _retell_api("GET", "/get-concurrency")),
                       ("/v2/list-phone-numbers", list_phone_numbers)]:
        try:
            r = call()
            print(f"  {path}: {json.dumps(r, ensure_ascii=False)[:300]}")
        except Exception as e:
            print(f"  {path}: {str(e)[:120]}")
