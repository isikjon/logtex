# -*- coding: utf-8 -*-
import json
import frappe
from logtex_crm.api.retell import _retell_api

CALL = "call_c38d663bec92c6561f15958b397"


def show(call_id=CALL):
    c = _retell_api("GET", "/v2/get-call/" + call_id)
    print(f"=== звонок {call_id} ===")
    print(f"  длительность={(c.get('duration_ms') or 0)/1000:.0f}с "
          f"причина={c.get('disconnection_reason')}")
    ca = c.get("call_analysis") or {}
    print(f"  summary: {(ca.get('call_summary') or '')[:200]}")
    print("  --- что бот ИЗВЛЁК ---")
    for k, v in (ca.get("custom_analysis_data") or {}).items():
        print(f"    {k} = {v!r}")
    print("  --- транскрипт ---")
    for line in (c.get("transcript") or "").split("\n")[:20]:
        print(f"    {line[:150]}")


def written():
    print("=== что записано в карточку CRM-DEAL-2026-00013 ===")
    f = ["organization", "bot_suggested_contact_name", "bot_suggested_company",
         "bot_suggested_email", "bot_suggested_mobile", "bot_call_summary",
         "bot_review_status", "interest_level", "call_outcome", "client_notes"]
    d = frappe.db.get_value("CRM Deal", "CRM-DEAL-2026-00013", f, as_dict=True) or {}
    for k, v in d.items():
        print(f"  {k} = {str(v)[:120]!r}")
    print("=== Quote Request по этому звонку ===")
    qr = frappe.get_all("Quote Request", filters={"source_retell_call_id": CALL},
                        fields=["name", "requested_product_text", "status"])
    print(f"  {qr or 'НЕ СОЗДАН'}")
    print("=== все Quote Request ===")
    print(f"  всего: {frappe.db.count('Quote Request')}")
    print("=== уведомления менеджеру по сделке ===")
    todo = frappe.get_all("ToDo", filters={"reference_type": "CRM Deal",
                                           "reference_name": "CRM-DEAL-2026-00013"},
                          fields=["name", "description"], limit=3)
    for t in todo:
        print(f"  {t.name}: {(t.description or '')[:90]}")


def org_lookup_gap():
    """Проверяем: ищет ли система карточку по телефону ОРГАНИЗАЦИИ."""
    from logtex_crm.api import utils
    print("=== поиск по телефонам организаций ===")
    orgs = frappe.get_all("CRM Organization",
                          filters={"custom_phone": ["not in", ["", None]]},
                          fields=["name", "custom_phone"], limit=6)
    for o in orgs:
        p = utils.find_party_by_phone(o.custom_phone)
        found = p.get("primary_name")
        print(f"  {o.name} ({o.custom_phone}) -> "
              f"{found or 'НЕ НАЙДЕНО — звонок уйдёт мимо карточки'}")
