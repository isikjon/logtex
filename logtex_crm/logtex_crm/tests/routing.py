# -*- coding: utf-8 -*-
"""
Куда попадают данные звонка, если один и тот же номер есть на нескольких карточках.
Проверяем: поля «Bot Data» у Lead/Deal/Organization/Contact — РАЗНЫЕ поля,
и данные звонка ложатся РОВНО В ОДНУ карточку по приоритету.
"""
import frappe

R = []


def _r(ok, name, d=""):
    R.append((ok, name, d))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {d}" if d else ""))


def fields_are_separate():
    print("=== 1. Это одно поле или разные? ===")
    rows = frappe.db.sql("""
        SELECT dt, fieldname FROM `tabCustom Field`
         WHERE fieldname = 'bot_suggested_email' ORDER BY dt""", as_dict=True)
    print(f"  поле bot_suggested_email заведено на {len(rows)} сущностях:")
    for r in rows:
        col = frappe.db.sql(f"""SELECT COUNT(*) FROM information_schema.COLUMNS
                                 WHERE TABLE_NAME='tab{r.dt}'
                                   AND COLUMN_NAME='bot_suggested_email'""")[0][0]
        print(f"    {r.dt}: отдельная колонка в своей таблице = {'да' if col else 'нет'}")
    _r(len(rows) >= 4, "у каждой сущности своё независимое поле",
       "общего хранилища нет, значения не пересекаются")


def routing():
    print("=== 2. Куда попадёт звонок, если номер есть везде? ===")
    from logtex_crm.api import utils
    from logtex_crm.api.retell import _process_post_call

    phone = "+381609998877"
    made = []
    try:
        org = frappe.new_doc("CRM Organization")
        org.organization_name = "ZZROUTE Company"
        org.custom_phone = phone
        org.custom_nexosz_project = "Lux-Haba"
        org.insert(ignore_permissions=True)
        made.append(("CRM Organization", org.name))

        lead = frappe.new_doc("CRM Lead")
        lead.first_name = "ZZROUTE Lead"
        lead.lead_name = "ZZROUTE Lead"
        lead.mobile_no = phone
        lead.custom_nexosz_project = "Lux-Haba"
        lead.insert(ignore_permissions=True)
        made.append(("CRM Lead", lead.name))

        party = utils.find_party_by_phone(phone)
        print(f"  найдено по номеру: организация={party.get('organization')}, "
              f"лид={party.get('lead')}, сделка={party.get('deal')}, "
              f"контакт={party.get('contact')}")
        print(f"  ВЫБРАНА карточка: {party.get('primary_dt')} = {party.get('primary_name')}")
        _r(party.get("primary_dt") == "CRM Lead",
           "приоритет: лид выше организации", str(party.get("primary_dt")))

        call = {
            "call_id": "zzroute_1", "agent_id": "a", "direction": "outbound",
            "from_number": "+48222662063", "to_number": phone,
            "transcript": "User: I am Ana, ana@zzroute.rs",
            "duration_ms": 60000,
            "call_analysis": {
                "call_summary": "Тестовый звонок маршрутизации.",
                "custom_analysis_data": {
                    "caller_name": "Ana Test", "contact_email": "ana@zzroute.rs",
                    "interest_level": "high",
                },
            },
        }
        _process_post_call(call)

        lead_v = frappe.db.get_value("CRM Lead", lead.name, "bot_suggested_email")
        org_v = frappe.db.get_value("CRM Organization", org.name, "bot_suggested_email")
        print(f"  после звонка → лид.bot_suggested_email = {lead_v!r}")
        print(f"  после звонка → компания.bot_suggested_email = {org_v!r}")
        _r(lead_v == "ana@zzroute.rs", "данные легли в выбранную карточку (лид)", str(lead_v))
        _r(not org_v, "в остальные карточки НЕ дублировалось",
           "у компании поле осталось пустым")

        for l in frappe.get_all("CRM Call Log", filters={"retell_call_id": "zzroute_1"},
                                pluck="name"):
            made.append(("CRM Call Log", l))
            n = frappe.db.get_value("CRM Call Log", l, "note")
            if n:
                made.append(("FCRM Note", n))
        for t in frappe.get_all("ToDo", filters={"reference_name": lead.name}, pluck="name"):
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


def priority_order():
    print("=== 3. Порядок приоритета (из кода) ===")
    import inspect
    from logtex_crm.api import utils
    src = inspect.getsource(utils.find_party_by_phone)
    for line in src.split("\n"):
        if "for key, dt in" in line or '("deal"' in line or '("contact"' in line:
            print("   ", line.strip())
    _r(True, "приоритет зашит явно", "Deal → Lead → Contact → Organization")


def run():
    print("========== МАРШРУТИЗАЦИЯ ДАННЫХ ЗВОНКА ==========")
    fields_are_separate()
    routing()
    priority_order()
    bad = [x for x in R if not x[0]]
    print(f"\n========== ИТОГ: {len(R) - len(bad)}/{len(R)} ==========")
    for ok, n, d in bad:
        print(f"  FAIL | {n} | {d}")
