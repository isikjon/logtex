# -*- coding: utf-8 -*-
"""Подготовка обзвона: номера в нужном формате и агент по имени."""
import frappe

R = []


def _r(ok, name, d=""):
    R.append((ok, name, d))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {d}" if d else ""))


def run():
    print("========== ЗАПУСК ОБЗВОНА ==========")
    from logtex_crm.api.retell import _e164, _resolve_agent_id

    # 1. номера приводятся к формату Retell
    for raw, expect in [
        ("+381 69 700818", "+38169700818"),
        ("+38163655074", "+38163655074"),
        ("+381 21 6915132", "+381216915132"),
        ("00381 32 373 533", "+38132373533"),
        ("+48 22 731 54 55", "+48227315455"),
    ]:
        got = _e164(raw)
        _r(got == expect, f"номер «{raw}»", f"-> {got}")
    _r(_e164("") is None, "пустой номер отбрасывается")
    _r(_e164(None) is None, "None отбрасывается")

    # 2. агент по имени превращается в код
    try:
        got = _resolve_agent_id("Haba Out Product1")
        _r(bool(got and got.startswith("agent_")), "имя бота -> код", str(got))
    except Exception as e:
        _r(False, "имя бота -> код", str(e)[:120])
    got = _resolve_agent_id("agent_1234567890")
    _r(got == "agent_1234567890", "готовый код проходит как есть", str(got))
    try:
        _resolve_agent_id("Такого бота нет")
        _r(False, "несуществующий бот", "ошибки не было")
    except Exception as e:
        _r("не найден" in str(e), "несуществующий бот -> понятная ошибка",
           str(e)[:80])

    # 3. что реально уйдёт в Retell по её кампании
    camp = frappe.get_all("Call Campaign", filters={"campaign_name": ["like", "%Serbia New%"]},
                          pluck="name")
    if camp:
        doc = frappe.get_doc("Call Campaign", camp[0])
        nums = [_e164(r.phone) for r in (doc.leads or []) if r.phone]
        bad = [n for n in nums if not n or len(n) < 8]
        print(f"  кампания {doc.name}: номеров {len(nums)}, непригодных {len(bad)}")
        for n in nums[:4]:
            print(f"      {n}")
        _r(not bad, "все номера кампании пригодны", f"плохих {len(bad)}")
        _r(bool(_resolve_agent_id(doc.get("retell_agent_id"))),
           "агент кампании определяется", str(doc.get("retell_agent_id")))

    bad = [x for x in R if not x[0]]
    print(f"\n========== ИТОГ: {len(R) - len(bad)}/{len(R)} ==========")
    for ok, n, d in bad:
        print(f"  FAIL | {n} | {d}")
