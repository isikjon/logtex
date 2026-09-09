# -*- coding: utf-8 -*-
"""Обзвон по номерам контактов: куда попадают результаты."""
import frappe

R = []


def _r(ok, name, d=""):
    R.append((ok, name, d))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {d}" if d else ""))


def run():
    print("========== ЗВОНОК ПО НОМЕРУ КОНТАКТА ==========")
    from logtex_crm.api.retell import _process_post_call
    from logtex_crm.api import utils
    made = []
    try:
        org = frappe.new_doc("CRM Organization")
        org.organization_name = "ZZCC Company"
        org.custom_nexosz_project = "Lux-Haba"
        org.country = "Serbia"
        org.responsible_manager = "Administrator"
        org.insert(ignore_permissions=True)
        made.append(("CRM Organization", org.name))

        c = frappe.new_doc("Contact")
        c.first_name = "ZZCC Milan"
        c.custom_organization = org.name
        c.mobile_no = "+381 60 777 11 22"      # с пробелами, как в реальной базе
        c.insert(ignore_permissions=True)
        made.append(("Contact", c.name))

        # страна должна унаследоваться от компании, а не встать Poland
        got_country = frappe.db.get_value("Contact", c.name, "country")
        _r(got_country == "Serbia", "страна взята у компании, а не Poland",
           str(got_country))
        _r(frappe.db.get_value("Contact", c.name, "custom_nexosz_project") == "Lux-Haba",
           "проект унаследован")

        # находится ли контакт по своему номеру
        p = utils.find_party_by_phone("+381607771122")
        _r(p.get("primary_dt") == "Contact" and p.get("primary_name") == c.name,
           "контакт находится по номеру",
           f"{p.get('primary_dt')}:{p.get('primary_name')}")

        call = {
            "call_id": "zzcc_1", "agent_id": "a", "direction": "outbound",
            "call_status": "ended", "disconnection_reason": "user_hangup",
            "from_number": "+48222662063", "to_number": "+381607771122",
            "transcript": "User: I am Milan, we need apples", "duration_ms": 75000,
            "call_analysis": {
                "call_summary": "Запрос на яблоки.",
                "custom_analysis_data": {
                    "caller_name": "Milan Petrovic",
                    "contact_email": "milan@zzcc.rs",
                    "interest_level": "high", "call_outcome": "Hot Request",
                    "product_request": "3 тонны яблок",
                },
            },
        }
        _process_post_call(call)

        d = frappe.db.get_value("Contact", c.name,
                                ["bot_suggested_contact_name", "bot_suggested_email",
                                 "bot_call_summary", "bot_review_status",
                                 "first_name"], as_dict=True)
        _r(d.bot_suggested_contact_name == "Milan Petrovic",
           "данные бота легли в карточку контакта", str(d.bot_suggested_contact_name))
        _r(d.bot_suggested_email == "milan@zzcc.rs", "email на проверку",
           str(d.bot_suggested_email))
        _r(d.first_name == "ZZCC Milan", "имя контакта НЕ перезаписано",
           str(d.first_name))
        _r(d.bot_review_status == "Не проверено", "статус проверки", str(d.bot_review_status))

        hist = frappe.get_all("Bot Suggestion", filters={"parent": c.name},
                              fields=["caller_name", "caller_email"])
        _r(bool(hist), "история звонка на контакте", str(hist))

        qr = frappe.get_all("Quote Request", filters={"source_retell_call_id": "zzcc_1"},
                            fields=["name", "contact", "organization", "caller_phone",
                                    "converted_deal"])
        _r(bool(qr), "запрос создан", qr[0].name if qr else "НЕТ")
        if qr:
            made.append(("Quote Request", qr[0].name))
            _r(qr[0].contact == c.name, "запрос привязан к контакту", str(qr[0].contact))
            _r(qr[0].organization == org.name, "и к компании контакта",
               str(qr[0].organization))
            _r(bool(qr[0].caller_phone), "телефон в запросе", str(qr[0].caller_phone))
            _r(bool(qr[0].converted_deal), "сделка создана автоматически",
               str(qr[0].converted_deal))
            if qr[0].converted_deal:
                made.append(("CRM Deal", qr[0].converted_deal))

        dup = frappe.get_all("CRM Lead", filters={"retell_call_id": "zzcc_1"}, pluck="name")
        _r(not dup, "лишний лид не создан", f"лидов {len(dup)}")
        made += [("CRM Lead", x) for x in dup]

        for l in frappe.get_all("CRM Call Log", filters={"retell_call_id": "zzcc_1"},
                                pluck="name"):
            made.append(("CRM Call Log", l))
            n = frappe.db.get_value("CRM Call Log", l, "note")
            if n:
                made.append(("FCRM Note", n))
        for t in frappe.get_all("ToDo", filters={"reference_name": c.name}, pluck="name"):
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
