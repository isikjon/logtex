# -*- coding: utf-8 -*-
"""E2E-прогон бизнес-логики на тестовых данных. Всё созданное удаляется в конце."""
import frappe

PREFIX = "ZZTEST "
created = []
RESULTS = []


def _r(ok, name, detail=""):
    RESULTS.append((ok, name, detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


def _track(dt, name):
    created.append((dt, name))
    return name


def t_lead_create():
    """Обычный сценарий: создание лида со всеми полями."""
    try:
        d = frappe.new_doc("CRM Lead")
        d.first_name = PREFIX + "Ivan"
        d.lead_name = PREFIX + "Ivan"
        d.organization = PREFIX + "Acme"
        d.email = "zztest@example.com"
        d.mobile_no = "+381600000001"
        d.custom_nexosz_project = "Lux-Haba"
        d.insert(ignore_permissions=True)
        _track("CRM Lead", d.name)
        _r(True, "создание лида", d.name)
        return d.name
    except Exception as e:
        _r(False, "создание лида", str(e)[:150])
        return None


def t_lead_without_project():
    """Граничный: проект обязателен — должно упасть."""
    try:
        d = frappe.new_doc("CRM Lead")
        d.first_name = PREFIX + "NoProject"
        d.insert(ignore_permissions=True)
        _track("CRM Lead", d.name)
        _r(False, "лид без проекта", "СОЗДАЛСЯ, хотя проект обязателен")
    except frappe.MandatoryError:
        _r(True, "лид без проекта", "корректно отклонён")
    except Exception as e:
        _r(True, "лид без проекта", f"отклонён: {type(e).__name__}")


def t_dedupe(lead_name):
    """Дубль по email должен дать предупреждение, но НЕ ронять сохранение."""
    try:
        d = frappe.new_doc("CRM Lead")
        d.first_name = PREFIX + "Dup"
        d.lead_name = PREFIX + "Dup"
        d.email = "zztest@example.com"      # тот же email
        d.custom_nexosz_project = "Lux-Haba"
        d.insert(ignore_permissions=True)
        _track("CRM Lead", d.name)
        _r(True, "дубль по email", "сохранён с предупреждением (не блокирует)")
    except Exception as e:
        _r(False, "дубль по email", f"заблокировал сохранение: {str(e)[:120]}")


def t_convert(lead_name):
    """Конвертация Lead→Deal + перенос звонков/заметок."""
    if not lead_name:
        _r(False, "конвертация", "нет исходного лида")
        return None
    try:
        # звонок и заметка на лиде — должны переехать на сделку
        cl = frappe.new_doc("CRM Call Log")
        cl.id = "zztest_call_1"
        cl.set("from", "+381600000001")
        cl.set("to", "+48222662063")
        cl.type = "Incoming"
        cl.status = "Completed"
        cl.duration = 42
        cl.telephony_medium = "Retell"
        cl.append("links", {"link_doctype": "CRM Lead", "link_name": lead_name})
        cl.flags.ignore_mandatory = True
        cl.insert(ignore_permissions=True)
        _track("CRM Call Log", cl.name)

        nt = frappe.new_doc("FCRM Note")
        nt.title = PREFIX + "note"
        nt.content = "test"
        nt.reference_doctype = "CRM Lead"
        nt.reference_docname = lead_name
        nt.flags.ignore_mandatory = True
        nt.insert(ignore_permissions=True)
        _track("FCRM Note", nt.name)

        from crm.fcrm.doctype.crm_lead.crm_lead import convert_to_deal
        deal = convert_to_deal(lead=lead_name)
        _track("CRM Deal", deal)
        _r(True, "конвертация Lead→Deal", str(deal))

        calls = frappe.get_all("Dynamic Link",
                               filters={"parenttype": "CRM Call Log",
                                        "link_doctype": "CRM Deal", "link_name": deal},
                               pluck="parent")
        _r(bool(calls), "перенос звонка на сделку", f"звонков: {len(calls)}")

        notes = frappe.get_all("FCRM Note",
                               filters={"reference_doctype": "CRM Deal",
                                        "reference_docname": deal}, pluck="name")
        _r(bool(notes), "перенос заметки на сделку", f"заметок: {len(notes)}")

        proj = frappe.db.get_value("CRM Deal", deal, "custom_nexosz_project")
        _r(bool(proj), "проект перенесён на сделку", str(proj))
        return deal
    except Exception as e:
        _r(False, "конвертация Lead→Deal", str(e)[:200])
        return None


def t_bot_scenario_new():
    """Сценарий 1: звонок на новый номер → лид заполняется каноном."""
    from logtex_crm.api.retell import _process_post_call
    call = {
        "call_id": "zztest_retell_new",
        "agent_id": "agent_test",
        "direction": "inbound",
        "from_number": "+381600000777",
        "to_number": "+48222662063",
        "transcript": "Agent: Hello. User: Hi, I am Marko from Bella Foods.",
        "recording_url": "https://example.com/rec.wav",
        "duration_ms": 61000,
        "call_analysis": {
            "call_summary": "Клиент интересуется заморозкой ягод.",
            "custom_analysis_data": {
                "caller_name": "Marko Petrov",
                "company_name": "Bella Foods",
                "contact_email": "marko@bellafoods.rs",
                "contact_phone_or_mobile": "+381600000777",
                "interest_level": "high",
                "call_outcome": "Hot Request",
                "counterparty_role": "Customer",
                "call_purpose_summary": "Хочет прайс на замороженную малину.",
                "product_request": "Замороженная малина, 20 тонн",
            },
        },
    }
    try:
        _process_post_call(call)
        lead = frappe.db.get_value("CRM Lead", {"retell_call_id": "zztest_retell_new"},
                                   ["name", "first_name", "organization", "email",
                                    "interest_level", "bot_call_summary"], as_dict=True)
        if not lead:
            _r(False, "бот: новый контакт", "лид не создан")
            return
        _track("CRM Lead", lead.name)
        _r(lead.organization == "Bella Foods", "бот: компания записана",
           str(lead.organization))
        _r(lead.email == "marko@bellafoods.rs", "бот: email записан", str(lead.email))
        _r(lead.interest_level == "High", "бот: интерес записан", str(lead.interest_level))
        _r(bool(lead.bot_call_summary), "бот: summary записано")

        log = frappe.db.get_value("CRM Call Log", {"retell_call_id": "zztest_retell_new"},
                                  ["name", "note", "recording_url_path", "transcript"],
                                  as_dict=True)
        if log:
            _track("CRM Call Log", log.name)
            _r(bool(log.note), "звонок: заметка Summary привязана", str(log.note))
            _r(bool(log.recording_url_path), "звонок: запись проигрывается",
               "recording_url_path заполнен")
            _r(bool(log.transcript), "звонок: транскрипт сохранён")
            if log.note:
                _track("FCRM Note", log.note)
        else:
            _r(False, "звонок создан", "Call Log не найден")

        qr = frappe.get_all("Quote Request",
                            filters={"source_retell_call_id": "zztest_retell_new"},
                            pluck="name")
        for q in qr:
            _track("Quote Request", q)
    except Exception as e:
        _r(False, "бот: новый контакт", str(e)[:200])


def t_bot_scenario_existing():
    """Сценарий 2: звонок по существующему контакту → теневые Bot Suggested поля."""
    from logtex_crm.api.retell import _process_post_call
    try:
        lead = frappe.new_doc("CRM Lead")
        lead.first_name = PREFIX + "Existing"
        lead.lead_name = PREFIX + "Existing"
        lead.organization = PREFIX + "OldCorp"
        lead.mobile_no = "+381600000888"
        lead.email = "old@corp.rs"
        lead.custom_nexosz_project = "Lux-Haba"
        lead.insert(ignore_permissions=True)
        _track("CRM Lead", lead.name)

        call = {
            "call_id": "zztest_retell_exist",
            "agent_id": "agent_test",
            "direction": "outbound",
            "from_number": "+48222662063",
            "to_number": "+381600000888",
            "transcript": "Agent: Hello. User: This is Ana from NewName Ltd.",
            "recording_url": "https://example.com/rec2.wav",
            "duration_ms": 30000,
            "call_analysis": {
                "call_summary": "Контакт сменил компанию.",
                "custom_analysis_data": {
                    "caller_name": "Ana Novak",
                    "company_name": "NewName Ltd",
                    "contact_email": "ana@newname.rs",
                    "interest_level": "middle",
                    "call_outcome": "Lead captured",
                },
            },
        }
        _process_post_call(call)
        d = frappe.db.get_value("CRM Lead", lead.name,
                                ["organization", "email", "bot_suggested_company",
                                 "bot_suggested_email", "bot_review_status"], as_dict=True)
        _r(d.organization == PREFIX + "OldCorp", "сценарий 2: канон НЕ перезаписан",
           f"осталось {d.organization}")
        _r(d.email == "old@corp.rs", "сценарий 2: email не перезаписан", str(d.email))
        _r(d.bot_suggested_company == "NewName Ltd", "сценарий 2: bot_suggested_company",
           str(d.bot_suggested_company))
        _r(d.bot_suggested_email == "ana@newname.rs", "сценарий 2: bot_suggested_email",
           str(d.bot_suggested_email))
        _r(d.bot_review_status == "Не проверено", "сценарий 2: статус ревью",
           str(d.bot_review_status))

        todo = frappe.get_all("ToDo", filters={"reference_type": "CRM Lead",
                                               "reference_name": lead.name}, pluck="name")
        _r(bool(todo), "сценарий 2: уведомление менеджеру (ToDo)", f"{len(todo)} шт")
        for t in todo:
            _track("ToDo", t)
        log = frappe.db.get_value("CRM Call Log",
                                  {"retell_call_id": "zztest_retell_exist"},
                                  ["name", "note"], as_dict=True)
        if log:
            _track("CRM Call Log", log.name)
            if log.note:
                _track("FCRM Note", log.note)
    except Exception as e:
        _r(False, "сценарий 2", str(e)[:200])


def t_own_company_filter():
    """Граничный: бот назвал СВОЮ компанию — поле должно очиститься, не записаться."""
    from logtex_crm.api.retell import _clean_company
    _r(_clean_company("Haba Foods") == "", "фильтр своей компании (Haba)", "очищается")
    _r(_clean_company("Amwals Trading") == "", "фильтр своей компании (Amwals)", "очищается")
    _r(_clean_company("Bella Foods") == "Bella Foods", "чужая компания проходит")
    _r(_clean_company(None) is None, "пустое значение не трогает поле")


def t_pipeline_filter():
    """Пайплайны: скрипт собирается из тегов на статусах."""
    from logtex_crm.setup.pipeline_ui import _pipeline_map_from_db
    for dt, label in [("CRM Deal Status", "сделки"), ("CRM Lead Status", "лиды")]:
        m = _pipeline_map_from_db(dt)
        _r(bool(m), f"пайплайны {label}: карта не пуста", f"{len(m)} пайплайнов")
        for p, stages in m.items():
            if not stages:
                _r(False, f"пайплайн {p}", "нет стадий")


def t_quote_request():
    """Quote Request создаётся при запросе товара."""
    qr = frappe.get_all("Quote Request",
                        filters={"source_retell_call_id": "zztest_retell_new"},
                        fields=["name", "requested_product_text"])
    _r(bool(qr), "Quote Request создан по запросу товара",
       qr[0].requested_product_text if qr else "не создан")


def cleanup():
    print("\n=== очистка тестовых данных ===")
    for dt, name in reversed(created):
        try:
            frappe.delete_doc(dt, name, force=True, ignore_permissions=True,
                              delete_permanently=True)
        except Exception:
            pass
    for dt in ["CRM Lead", "CRM Deal", "CRM Organization", "Contact"]:
        for r in frappe.get_all(dt, filters={"name": ["like", "%ZZTEST%"]}, pluck="name"):
            try:
                frappe.delete_doc(dt, r, force=True, ignore_permissions=True,
                                  delete_permanently=True)
            except Exception:
                pass
    frappe.db.commit()
    print("  удалено")


def run():
    print("========== E2E ПРОГОН ==========")
    lead = t_lead_create()
    t_lead_without_project()
    t_dedupe(lead)
    t_convert(lead)
    t_own_company_filter()
    t_bot_scenario_new()
    t_bot_scenario_existing()
    t_quote_request()
    t_pipeline_filter()
    cleanup()
    fails = [r for r in RESULTS if not r[0]]
    print(f"\n========== ИТОГ: {len(RESULTS) - len(fails)}/{len(RESULTS)} прошло ==========")
    for ok, name, detail in fails:
        print(f"  FAIL | {name} | {detail}")
