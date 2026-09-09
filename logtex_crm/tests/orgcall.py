# -*- coding: utf-8 -*-
"""E2E: звонок по номеру ОРГАНИЗАЦИИ из базы (основной сценарий обзвона)."""
import frappe

R = []


def _r(ok, name, d=""):
    R.append((ok, name, d))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {d}" if d else ""))


def run():
    print("========== ЗВОНОК ПО НОМЕРУ КОМПАНИИ ИЗ БАЗЫ ==========")
    from logtex_crm.api import utils
    from logtex_crm.api.retell import _process_post_call

    org_name = "ZZORG Test Company"
    phone = "+381601119988"
    created = []
    try:
        org = frappe.new_doc("CRM Organization")
        org.organization_name = org_name
        org.custom_phone = phone
        org.custom_nexosz_project = "Lux-Haba"
        org.insert(ignore_permissions=True)
        created.append(("CRM Organization", org.name))

        # 1. Находится ли компания по своему номеру
        p = utils.find_party_by_phone(phone)
        _r(p.get("primary_dt") == "CRM Organization" and p.get("primary_name") == org.name,
           "поиск находит компанию по её номеру",
           f"{p.get('primary_dt')}:{p.get('primary_name')}")

        # 2. Полный прогон звонка (повторный контакт → сценарий 2)
        call = {
            "call_id": "zzorg_call_1",
            "agent_id": "agent_test",
            "direction": "outbound",
            "from_number": "+48222662063",
            "to_number": phone,
            "transcript": "Agent: Hello. User: This is Marta, we need frozen cherries.",
            "recording_url": "https://example.com/r.wav",
            "duration_ms": 95000,
            "call_analysis": {
                "call_summary": "Марта запросила предложение на 15 тонн вишни.",
                "custom_analysis_data": {
                    "caller_name": "Marta Kovac",
                    "company_name": "ZZORG Test Company",
                    "contact_email": "marta@zzorg.rs",
                    "contact_phone_or_mobile": "+381601119988",
                    "contact_whatsapp": "+381601119977",
                    "interest_level": "high",
                    "call_outcome": "Hot Request",
                    "counterparty_role": "Customer",
                    "call_purpose_summary": "Запрос предложения на вишню.",
                    "product_request": "15 тонн замороженной вишни",
                },
            },
        }
        _process_post_call(call)

        d = frappe.db.get_value(
            "CRM Organization", org.name,
            ["bot_suggested_contact_name", "bot_suggested_email", "bot_suggested_mobile",
             "bot_call_summary", "bot_review_status", "interest_level", "call_outcome",
             "organization_name", "retell_call_id"], as_dict=True) or {}

        _r(d.get("bot_suggested_contact_name") == "Marta Kovac",
           "имя контакта записано в карточку компании", str(d.get("bot_suggested_contact_name")))
        _r(d.get("bot_suggested_email") == "marta@zzorg.rs",
           "новый email записан", str(d.get("bot_suggested_email")))
        _r(bool(d.get("bot_suggested_mobile")), "новый телефон/WhatsApp записан",
           str(d.get("bot_suggested_mobile")))
        _r(bool(d.get("bot_call_summary")), "summary записано в карточку компании")
        _r(d.get("bot_review_status") == "Не проверено", "статус ревью выставлен",
           str(d.get("bot_review_status")))
        _r(d.get("interest_level") == "High", "интерес записан", str(d.get("interest_level")))
        _r(d.get("organization_name") == org_name,
           "название компании НЕ перезаписано ботом", str(d.get("organization_name")))

        # 3. Quote Request от существующей компании
        qr = frappe.get_all("Quote Request",
                            filters={"source_retell_call_id": "zzorg_call_1"},
                            fields=["name", "requested_product_text", "organization",
                                    "status"])
        _r(bool(qr), "Quote Request создан",
           f"{qr[0].requested_product_text} / организация={qr[0].organization}" if qr else "НЕТ")
        if qr:
            created.append(("Quote Request", qr[0].name))
            _r(qr[0].organization == org.name,
               "запрос привязан к карточке компании", str(qr[0].organization))

        # 4. Звонок виден на карточке компании
        links = frappe.get_all("Dynamic Link",
                               filters={"parenttype": "CRM Call Log",
                                        "link_doctype": "CRM Organization",
                                        "link_name": org.name}, pluck="parent")
        _r(bool(links), "звонок привязан к карточке компании", f"{len(links)} шт")
        for l in links:
            created.append(("CRM Call Log", l))
            note = frappe.db.get_value("CRM Call Log", l, "note")
            if note:
                created.append(("FCRM Note", note))
                _r(True, "заметка Summary+транскрипт создана", str(note))

        # 5. Уведомление ответственному
        todo = frappe.get_all("ToDo", filters={"reference_type": "CRM Organization",
                                               "reference_name": org.name}, pluck="name")
        _r(bool(todo), "уведомление менеджеру создано", f"{len(todo)} шт")
        created += [("ToDo", t) for t in todo]

        # 6. Новый лид-дубль НЕ создан
        dup = frappe.get_all("CRM Lead", filters={"retell_call_id": "zzorg_call_1"},
                             pluck="name")
        _r(not dup, "лишний лид-дубль не создан", f"создано лидов: {len(dup)}")
        created += [("CRM Lead", x) for x in dup]

    except Exception as e:
        _r(False, "прогон", f"{type(e).__name__}: {str(e)[:200]}")
    finally:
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
