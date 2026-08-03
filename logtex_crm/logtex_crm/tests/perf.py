# -*- coding: utf-8 -*-
"""Производительность, индексы и качество данных."""
import time
import frappe

R = []


def _r(ok, name, detail=""):
    R.append((ok, name, detail))
    print(f"  [{'ok' if ok else 'ВНИМАНИЕ'}] {name}" + (f" — {detail}" if detail else ""))


def t_query_speed():
    """Списки должны открываться быстро."""
    for dt in ["CRM Lead", "CRM Deal", "CRM Organization", "Contact", "CRM Call Log"]:
        t = time.time()
        frappe.get_all(dt, fields=["name"], limit=100, order_by="modified desc")
        ms = (time.time() - t) * 1000
        _r(ms < 500, f"выборка 100 из {dt}", f"{ms:.0f} мс")


def t_indexes():
    """Поля, по которым ищем при каждом звонке, должны быть проиндексированы."""
    hot = [("CRM Lead", "mobile_no"), ("CRM Lead", "phone"), ("CRM Lead", "email"),
           ("CRM Call Log", "retell_call_id"), ("CRM Call Log", "id")]
    for dt, fld in hot:
        table = f"tab{dt}"
        try:
            idx = frappe.db.sql(f"SHOW INDEX FROM `{table}` WHERE Column_name=%s", fld)
            _r(bool(idx), f"индекс {dt}.{fld}",
               "есть" if idx else "НЕТ — поиск по номеру будет тормозить на объёме")
        except Exception as e:
            _r(False, f"индекс {dt}.{fld}", str(e)[:80])


def t_orphans():
    """Висячие ссылки: заметки/звонки на удалённые карточки."""
    bad = 0
    for n in frappe.get_all("FCRM Note",
                            filters={"reference_doctype": ["is", "set"]},
                            fields=["name", "reference_doctype", "reference_docname"]):
        if n.reference_docname and not frappe.db.exists(n.reference_doctype,
                                                       n.reference_docname):
            bad += 1
    _r(bad == 0, "заметки без карточки", f"{bad} висячих")

    bad2 = 0
    for dl in frappe.get_all("Dynamic Link",
                             filters={"parenttype": "CRM Call Log"},
                             fields=["name", "link_doctype", "link_name"]):
        if dl.link_name and not frappe.db.exists(dl.link_doctype, dl.link_name):
            bad2 += 1
    _r(bad2 == 0, "привязки звонков к удалённым карточкам", f"{bad2} висячих")


def t_duplicates():
    """Реальные дубли в базе — то, ради чего делали дедуп."""
    from logtex_crm.api.dedupe import _normalize
    for dt, field, kind in [("CRM Organization", "organization_name", "text"),
                            ("CRM Lead", "email", "email"),
                            ("Contact", "mobile_no", "phone")]:
        if not frappe.get_meta(dt).has_field(field):
            continue
        seen, dups = {}, []
        for r in frappe.get_all(dt, fields=["name", field]):
            v = r.get(field)
            if not v:
                continue
            k = _normalize(str(v), kind)
            if not k:
                continue
            if k in seen:
                dups.append((seen[k], r.name, v))
            else:
                seen[k] = r.name
        _r(True, f"дубли {dt}.{field}", f"{len(dups)} пар" if dups else "нет")
        for a, b, v in dups[:5]:
            print(f"      • {a} <-> {b} ({v})")


def t_data_quality():
    """Заполненность ключевых полей."""
    for dt in ["CRM Lead", "CRM Deal", "CRM Organization"]:
        total = frappe.db.count(dt)
        if not total:
            continue
        meta = frappe.get_meta(dt)
        for f in ["custom_nexosz_project", "responsible_manager"]:
            if not meta.has_field(f):
                continue
            empty = frappe.db.count(dt, {f: ["in", ["", None]]})
            pct = 100 * (total - empty) / total
            _r(pct >= 50 or f != "custom_nexosz_project",
               f"{dt}.{f} заполнено", f"{total - empty}/{total} ({pct:.0f}%)")


def t_table_sizes():
    """Разрастание таблиц (Error Log/Version часто раздувают базу)."""
    for t in ["Error Log", "Version", "Activity Log", "Email Queue", "Communication",
              "Scheduled Job Log"]:
        try:
            n = frappe.db.count(t)
            _r(n < 50000, f"размер {t}", f"{n} записей")
        except Exception:
            pass


def run():
    print("========== ПРОИЗВОДИТЕЛЬНОСТЬ И ДАННЫЕ ==========")
    for fn in (t_query_speed, t_indexes, t_orphans, t_duplicates, t_data_quality,
               t_table_sizes):
        try:
            fn()
        except Exception as e:
            _r(False, fn.__name__, f"упало: {e}")
    bad = [x for x in R if not x[0]]
    print(f"\n========== ИТОГ: {len(R) - len(bad)}/{len(R)} ==========")
    for ok, n, d in bad:
        print(f"  ВНИМАНИЕ | {n} | {d}")
