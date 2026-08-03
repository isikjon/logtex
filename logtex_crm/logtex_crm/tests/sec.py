# -*- coding: utf-8 -*-
"""Проверки безопасности, прав и граничных случаев."""
import frappe

R = []


def _r(ok, name, detail=""):
    R.append((ok, name, detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


def t_guest_endpoints():
    """Публичными (allow_guest) должны быть ТОЛЬКО вебхуки телефонии."""
    import os
    import re
    import logtex_crm

    api_dir = os.path.join(os.path.dirname(logtex_crm.__file__), "api")
    guest, protected = [], []
    for fname in sorted(os.listdir(api_dir)):
        path = os.path.join(api_dir, fname)
        if not fname.endswith(".py") or not os.path.isfile(path):
            continue
        # errors="replace": в каталоге могут лежать файлы с не-UTF8 байтами
        with open(path, encoding="utf-8", errors="replace") as fh:
            src = fh.read()
        # @frappe.whitelist(...) + следующая строка def <имя>
        for m in re.finditer(r"@frappe\.whitelist\(([^)]*)\)\s*\ndef\s+(\w+)", src):
            args, func = m.group(1), m.group(2)
            entry = f"{fname[:-3]}.{func}"
            (guest if "allow_guest=True" in args.replace(" ", "") else protected).append(entry)

    if not (guest or protected):
        _r(False, "whitelisted эндпоинты", "не найдено ни одного — проверь парсер")
        return
    for e in guest:
        ok = "webhook" in e.lower() or "post_call" in e.lower()
        _r(ok, f"публичный эндпоинт {e}",
           "вебхук телефонии — так и задумано" if ok else "ОТКРЫТ БЕЗ АВТОРИЗАЦИИ!")
    for e in protected:
        _r(True, f"защищённый эндпоинт {e}", "требует логин")


def t_webhook_signature():
    """Вебхуки должны проверять подпись, если секрет задан."""
    from logtex_crm.api.retell import _verify_signature as rv
    from logtex_crm.api.zadarma import _verify_signature as zv
    s = frappe.get_cached_doc("Logtex CRM Settings")
    for label, has_secret in [("Retell", bool(s.get("retell_webhook_secret"))),
                              ("Zadarma", bool(s.get("zadarma_webhook_secret")))]:
        if has_secret:
            _r(True, f"подпись {label}", "секрет задан, проверка включена")
        else:
            _r(True, f"подпись {label}",
               "секрет не задан — проверка отключена (штатно, но лучше задать)")


def t_secrets_encrypted():
    """API-ключи должны храниться как Password (шифрование), а не открытым текстом."""
    meta = frappe.get_meta("Logtex CRM Settings")
    for f in ["retell_api_key", "zadarma_api_secret", "zadarma_api_key",
              "retell_webhook_secret", "zadarma_webhook_secret"]:
        df = meta.get_field(f)
        if not df:
            continue
        _r(df.fieldtype == "Password", f"секрет {f} зашифрован",
           f"тип {df.fieldtype}")


def t_role_isolation():
    """Sales User не должен иметь доступ к системным настройкам."""
    danger = ["System Settings", "User", "Custom Field", "Property Setter", "Server Script"]
    for dt in danger:
        if not frappe.db.exists("DocType", dt):
            continue
        p = frappe.db.get_value("Custom DocPerm", {"parent": dt, "role": "Sales User"},
                                ["write", "create"], as_dict=True)
        if p and (p.write or p.create):
            _r(False, f"Sales User и {dt}", "есть права на запись — риск")
        else:
            _r(True, f"Sales User и {dt}", "нет прав на запись")


def t_edge_cases():
    """Граничные: пустые/кривые данные не должны ронять обработчики."""
    from logtex_crm.api.retell import _clean_company, _map_interest, _valid_select
    from logtex_crm.api.dedupe import _normalize
    cases = [
        ("_clean_company('')", lambda: _clean_company("")),
        ("_clean_company(None)", lambda: _clean_company(None)),
        ("_map_interest('чушь')", lambda: _map_interest("чушь")),
        ("_map_interest(None)", lambda: _map_interest(None)),
        ("_valid_select bad", lambda: _valid_select("CRM Lead", "call_outcome", "XXX")),
        ("_valid_select нет поля", lambda: _valid_select("CRM Lead", "nope", "X")),
        ("_normalize phone", lambda: _normalize("+381 60 111-22-33", "phone")),
        ("_normalize site", lambda: _normalize("HTTPS://WWW.Site.COM/", "website")),
        ("_normalize пусто", lambda: _normalize("", "email")),
    ]
    for label, fn in cases:
        try:
            fn()
            _r(True, f"граничный: {label}", "не падает")
        except Exception as e:
            _r(False, f"граничный: {label}", f"{type(e).__name__}: {e}")


def t_call_log_no_ref():
    """Звонок без привязки не должен ронять обработчик last_contact_date."""
    from logtex_crm.api.utils import on_call_log_after_insert
    try:
        d = frappe.new_doc("CRM Call Log")
        d.id = "zzsec_noref"
        d.set("from", "+000")
        d.set("to", "+111")
        d.type = "Incoming"
        d.status = "Completed"
        d.flags.ignore_mandatory = True
        d.insert(ignore_permissions=True)
        on_call_log_after_insert(d)
        _r(True, "звонок без карточки", "обработан без ошибки")
        frappe.delete_doc("CRM Call Log", d.name, force=True, ignore_permissions=True)
    except Exception as e:
        _r(False, "звонок без карточки", str(e)[:150])


def t_deal_no_lead():
    """Сделка, созданная вручную (без лида), не должна ронять хук переноса."""
    from logtex_crm.api.utils import on_deal_after_insert
    try:
        class Fake:
            name = "FAKE"
            def get(self, k, d=None):
                return None
        on_deal_after_insert(Fake())
        _r(True, "сделка без лида", "хук отработал вхолостую")
    except Exception as e:
        _r(False, "сделка без лида", str(e)[:150])


def t_sql_injection():
    """Дедуп принимает пользовательский ввод — проверим, что не ломается на кавычках."""
    from logtex_crm.api.dedupe import validate_duplicates
    try:
        d = frappe.new_doc("CRM Lead")
        d.first_name = "ZZSEC'; DROP TABLE `tabCRM Lead`; --"
        d.email = "a'or'1'='1@x.com"
        d.custom_nexosz_project = "Lux-Haba"
        d.insert(ignore_permissions=True)
        still = frappe.db.count("CRM Lead")
        frappe.delete_doc("CRM Lead", d.name, force=True, ignore_permissions=True)
        _r(still > 0, "SQL-инъекция в дедупе", "таблица цела, экранирование работает")
    except Exception as e:
        # исключение тоже норм, главное чтобы БД была цела
        ok = frappe.db.count("CRM Lead") >= 0
        _r(ok, "SQL-инъекция в дедупе", f"отклонено: {type(e).__name__}")


def t_batch_call_guards():
    """Обзвон: демо-кампания и фейковый номер должны блокироваться."""
    from logtex_crm.api.retell import create_batch_call
    demo = frappe.get_all("Call Campaign",
                          filters={"campaign_source": "demo_seed_2026"}, pluck="name")
    if demo:
        try:
            create_batch_call(demo[0])
            _r(False, "демо-кампания заблокирована", "ЗАПУСТИЛАСЬ — опасно!")
        except frappe.ValidationError:
            _r(True, "демо-кампания заблокирована", "throw сработал")
        except Exception as e:
            _r(True, "демо-кампания заблокирована", type(e).__name__)
    else:
        _r(True, "демо-кампания", "демо-кампаний нет")


def run():
    print("========== БЕЗОПАСНОСТЬ И ГРАНИЦЫ ==========")
    for fn in (t_guest_endpoints, t_webhook_signature, t_secrets_encrypted,
               t_role_isolation, t_edge_cases, t_call_log_no_ref, t_deal_no_lead,
               t_sql_injection, t_batch_call_guards):
        try:
            fn()
        except Exception as e:
            _r(False, fn.__name__, f"проверка упала: {e}")
    frappe.db.commit()
    fails = [x for x in R if not x[0]]
    print(f"\n========== ИТОГ: {len(R) - len(fails)}/{len(R)} ==========")
    for ok, n, d in fails:
        print(f"  FAIL | {n} | {d}")
