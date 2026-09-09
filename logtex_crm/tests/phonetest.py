# -*- coding: utf-8 -*-
"""Проверка поиска карточки по номеру — горячий путь каждого звонка."""
import time
import frappe
from logtex_crm.api import utils

R = []


def _r(ok, name, d=""):
    R.append((ok, name, d))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {d}" if d else ""))


def run():
    print("========== ПОИСК ПО НОМЕРУ ==========")
    created = []
    try:
        lead = frappe.new_doc("CRM Lead")
        lead.first_name = "ZZPHONE Test"
        lead.lead_name = "ZZPHONE Test"
        lead.mobile_no = "+381641234567"
        lead.phone = "+381641234567"
        lead.custom_nexosz_project = "Lux-Haba"
        lead.insert(ignore_permissions=True)
        created.append(("CRM Lead", lead.name))

        # разные форматы одного номера — все должны найти карточку
        variants = [
            "+381641234567",
            "381641234567",
            "00381641234567",
            "+381 64 123-45-67",
            "0641234567",
        ]
        for v in variants:
            t = time.time()
            p = utils.find_party_by_phone(v)
            ms = (time.time() - t) * 1000
            found = p.get("primary_name") == lead.name
            _r(found, f"формат «{v}»",
               f"{'найден' if found else 'НЕ найден'} за {ms:.0f} мс")

        # мусорные входные данные не должны ронять
        for bad in ["", None, "abc", "+", "00000"]:
            try:
                utils.find_party_by_phone(bad)
                _r(True, f"мусорный ввод {bad!r}", "не падает")
            except Exception as e:
                _r(False, f"мусорный ввод {bad!r}", f"{type(e).__name__}: {e}")

        # неизвестный номер — пусто, без ошибки
        p = utils.find_party_by_phone("+15550001111")
        _r(not p.get("primary_name"), "неизвестный номер", "карточка не найдена (верно)")
    except Exception as e:
        _r(False, "подготовка", str(e)[:150])
    finally:
        for dt, n in created:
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
