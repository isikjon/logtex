# -*- coding: utf-8 -*-
"""Комплексный аудит системы. Только чтение — ничего не меняет."""
import json
import frappe

ISSUES = []


def _bad(sev, area, msg):
    ISSUES.append((sev, area, msg))
    print(f"  [{sev}] {area}: {msg}")


def _ok(area, msg):
    print(f"  [ok] {area}: {msg}")


def check_doctypes():
    print("\n=== 1. DocTypes нашего приложения ===")
    ours = frappe.get_all("DocType", filters={"module": ["like", "%ogtex%"]},
                          fields=["name", "istable", "issingle"])
    for d in ours:
        cnt = "-" if (d.istable or d.issingle) else frappe.db.count(d.name)
        _ok("doctype", f"{d.name} (записей: {cnt})")
    if not ours:
        _bad("WARN", "doctype", "не найдено ни одного DocType модуля logtex")


def check_custom_fields():
    print("\n=== 2. Кастомные поля: битые Link/Select ===")
    for cf in frappe.get_all("Custom Field",
                             fields=["name", "dt", "fieldname", "fieldtype", "options",
                                     "reqd", "label"]):
        if cf.fieldtype == "Link":
            if not cf.options:
                _bad("ERR", "field", f"{cf.dt}.{cf.fieldname}: Link без options")
            elif not frappe.db.exists("DocType", cf.options):
                _bad("ERR", "field",
                     f"{cf.dt}.{cf.fieldname}: Link на несуществующий {cf.options}")
        if cf.fieldtype == "Select" and cf.options:
            opts = cf.options.split("\n")
            if opts and opts[0].strip():
                _bad("WARN", "field",
                     f"{cf.dt}.{cf.fieldname}: Select без пустой первой опции "
                     f"(автопроставится '{opts[0].strip()}')")
        if not cf.label:
            _bad("WARN", "field", f"{cf.dt}.{cf.fieldname}: без label")


def check_layouts():
    print("\n=== 3. Раскладки: ссылки на несуществующие поля ===")
    for name in frappe.get_all("CRM Fields Layout", pluck="name"):
        raw = frappe.db.get_value("CRM Fields Layout", name, "layout")
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except Exception as e:
            _bad("ERR", "layout", f"{name}: битый JSON {e}")
            continue
        dt = name.rsplit("-", 1)[0]
        if not frappe.db.exists("DocType", dt):
            continue
        meta = frappe.get_meta(dt)
        missing = []

        def walk(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    if k == "fields" and isinstance(v, list):
                        for f in v:
                            fn = f if isinstance(f, str) else (f or {}).get("fieldname")
                            if fn and not meta.has_field(fn):
                                missing.append(fn)
                    else:
                        walk(v)
            elif isinstance(o, list):
                for x in o:
                    walk(x)
        walk(data)
        if missing:
            _bad("ERR", "layout", f"{name}: нет полей {sorted(set(missing))}")
        else:
            _ok("layout", f"{name}: чисто")


def check_form_scripts():
    print("\n=== 4. Form Scripts ===")
    for s in frappe.get_all("CRM Form Script",
                            fields=["name", "dt", "enabled", "script"]):
        if not s.enabled:
            _bad("WARN", "script", f"{s.name}: выключен")
            continue
        if "export " in (s.script or ""):
            _bad("ERR", "script", f"{s.name}: содержит export — упадёт SyntaxError")
        else:
            _ok("script", f"{s.name} ({s.dt}) включён")


def check_permissions():
    print("\n=== 5. Права ролей на ключевых доктайпах ===")
    targets = ["CRM Lead", "CRM Deal", "CRM Organization", "Contact",
               "CRM Call Log", "Quote Request", "Call Campaign"]
    roles = ["System Manager", "Sales Manager", "Sales User"]
    for dt in targets:
        if not frappe.db.exists("DocType", dt):
            _bad("ERR", "perm", f"{dt}: доктайпа нет")
            continue
        for role in roles:
            p = frappe.db.get_value("Custom DocPerm",
                                    {"parent": dt, "role": role},
                                    ["read", "write", "create", "delete", "import"],
                                    as_dict=True)
            if not p:
                p = frappe.db.get_value("DocPerm", {"parent": dt, "role": role},
                                        ["read", "write", "create", "delete", "import"],
                                        as_dict=True)
            if not p:
                _bad("WARN", "perm", f"{dt} / {role}: правил нет")
            elif not p.get("read"):
                _bad("ERR", "perm", f"{dt} / {role}: нет чтения")
            else:
                _ok("perm", f"{dt} / {role}: r={p.read} w={p.write} c={p.create} "
                            f"d={p.delete} imp={p.get('import')}")


def check_data_integrity():
    print("\n=== 6. Целостность данных ===")
    # битые ссылки на проект
    projects = set(frappe.get_all("Nexosz Project", pluck="name"))
    for dt in ["CRM Lead", "CRM Deal", "CRM Organization", "Contact"]:
        if not frappe.get_meta(dt).has_field("custom_nexosz_project"):
            continue
        rows = frappe.get_all(dt, fields=["name", "custom_nexosz_project"],
                              filters={"custom_nexosz_project": ["not in", [""]]})
        bad = [r.name for r in rows
               if r.custom_nexosz_project and r.custom_nexosz_project not in projects]
        if bad:
            _bad("ERR", "data", f"{dt}: несуществующий проект у {bad[:5]}")
        empty = frappe.db.count(dt, {"custom_nexosz_project": ["in", ["", None]]})
        if empty:
            _bad("WARN", "data", f"{dt}: без проекта {empty} записей")
    # звонки без привязки
    total = frappe.db.count("CRM Call Log")
    linked = len(set(frappe.get_all("Dynamic Link",
                                    filters={"parenttype": "CRM Call Log"},
                                    pluck="parent")))
    if total and linked < total:
        _bad("WARN", "data", f"звонки без привязки к карточке: {total - linked} из {total}")
    else:
        _ok("data", f"все {total} звонков привязаны")
    # записи/транскрипт
    no_rec = frappe.db.count("CRM Call Log", {"recording_url": ["in", ["", None]]})
    if no_rec:
        _bad("WARN", "data", f"звонков без записи: {no_rec}")


def check_errors():
    print("\n=== 7. Свежие ошибки (сутки) ===")
    rows = frappe.get_all("Error Log",
                          filters={"creation": [">", frappe.utils.add_days(None, -1)]},
                          fields=["name", "method", "error"], limit=200)
    if not rows:
        _ok("errors", "за сутки ошибок нет")
        return
    buckets = {}
    for r in rows:
        key = (r.method or (r.error or "")[:60]).strip()[:80]
        buckets[key] = buckets.get(key, 0) + 1
    for k, v in sorted(buckets.items(), key=lambda x: -x[1])[:10]:
        _bad("WARN", "errors", f"x{v}: {k}")


def check_scheduler():
    print("\n=== 8. Планировщик и фоновые задачи ===")
    # в разных версиях флаг лежит по-разному
    paused = frappe.db.get_single_value("System Settings", "pause_scheduler") \
        if frappe.get_meta("System Settings").has_field("pause_scheduler") else 0
    from frappe.utils.scheduler import is_scheduler_inactive
    try:
        inactive = is_scheduler_inactive(verbose=False)
    except Exception:
        inactive = None
    if paused or inactive:
        _bad("ERR", "scheduler", "планировщик НЕ работает (не будет почты/крона)")
    else:
        _ok("scheduler", "активен")
    # наши задачи на месте?
    for m in ["logtex_crm.api.retell.reconcile_running_campaigns",
              "logtex_crm.setup.mail_guard.auto_recover"]:
        if frappe.db.exists("Scheduled Job Type", {"method": m}):
            _ok("scheduler", f"задача {m.split('.')[-1]} зарегистрирована")
        else:
            _bad("WARN", "scheduler", f"задача {m} не зарегистрирована")
    for j in frappe.get_all("Scheduled Job Type",
                            filters={"stopped": 1}, fields=["name", "method"]):
        _bad("WARN", "scheduler", f"остановлена задача {j.method}")


def check_email():
    print("\n=== 9. Почта ===")
    for a in frappe.get_all("Email Account",
                            filters={"email_id": ["like", "%@%"]},
                            fields=["name", "email_id", "enable_incoming",
                                    "enable_outgoing", "default_outgoing"]):
        _ok("email", f"{a.email_id}: in={a.enable_incoming} out={a.enable_outgoing} "
                     f"default_out={a.default_outgoing}")
    q = {}
    for r in frappe.get_all("Email Queue", fields=["status"]):
        q[r.status] = q.get(r.status, 0) + 1
    if q:
        print(f"  очередь: {q}")
    if not frappe.db.count("Email Account", {"default_outgoing": 1}):
        _bad("ERR", "email", "нет ящика по умолчанию для отправки")


def check_settings():
    print("\n=== 10. Настройки интеграций ===")
    try:
        s = frappe.get_cached_doc("Logtex CRM Settings")
    except Exception as e:
        _bad("ERR", "settings", f"не читаются: {e}")
        return
    for f in ["zadarma_enabled", "retell_enabled", "notify_on_bot_suggestion",
              "auto_create_lead_on_call", "dedupe_strict", "default_project",
              "retell_default_from_number"]:
        if s.meta.has_field(f):
            _ok("settings", f"{f} = {s.get(f)}")
    for secret in ["zadarma_api_key", "retell_api_key"]:
        if s.meta.has_field(secret) and not s.get(secret):
            _bad("WARN", "settings", f"{secret} пуст")


def run():
    print("========== АУДИТ СИСТЕМЫ ==========")
    for fn in (check_doctypes, check_custom_fields, check_layouts, check_form_scripts,
               check_permissions, check_data_integrity, check_errors, check_scheduler,
               check_email, check_settings):
        try:
            fn()
        except Exception as e:
            _bad("ERR", fn.__name__, f"проверка упала: {e}")
    errs = [i for i in ISSUES if i[0] == "ERR"]
    warns = [i for i in ISSUES if i[0] == "WARN"]
    print(f"\n========== ИТОГ: ошибок {len(errs)}, предупреждений {len(warns)} ==========")
    for sev, area, msg in errs + warns:
        print(f"  {sev} | {area} | {msg}")
