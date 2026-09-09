# -*- coding: utf-8 -*-
"""Живые проверки интеграций (реальные вызовы к API)."""
import frappe


def check():
    print("=== Zadarma: ключ читается и API отвечает ===")
    try:
        from logtex_crm.api.zadarma import _zadarma_api
        r = _zadarma_api("GET", "/v1/info/balance/")
        print(f"  [PASS] Zadarma API: status={r.get('status')} "
              f"balance={r.get('balance')} {r.get('currency','')}")
    except Exception as e:
        print(f"  [FAIL] Zadarma API: {type(e).__name__}: {str(e)[:180]}")

    print("=== Retell: ключ читается и API отвечает ===")
    try:
        from logtex_crm.api.retell import get_agent, list_agents
        agents = list_agents()
        n = len(agents) if isinstance(agents, list) else "?"
        print(f"  [PASS] Retell API: агентов {n}")
        if isinstance(agents, list):
            for row in agents[:6]:
                # В списке настроек бота нет — тянем карточку по коду.
                pcad = (get_agent(row.get("agent_id")).get("post_call_analysis_data")
                        or [])
                print(f"    - {row.get('agent_name')}: полей извлечения {len(pcad)}"
                      f"{'  [ПУСТО!]' if not pcad else ''}")
    except Exception as e:
        print(f"  [FAIL] Retell API: {type(e).__name__}: {str(e)[:180]}")

    print("=== Вебхуки: URL, которые прописаны в кабинетах ===")
    site = frappe.local.site
    print(f"  Zadarma: https://{site}/api/method/logtex_crm.api.zadarma.webhook")
    print(f"  Retell:  https://{site}/api/method/logtex_crm.api.retell.post_call")

    print("=== Номера и маршрутизация ===")
    s = frappe.get_single("Logtex CRM Settings")
    rows = s.get("number_map") or []
    if not rows:
        print("  [WARN] маппинг номеров пуст — проект берётся из default_project")
    for r in rows:
        print(f"  {r.get('number')} -> проект {r.get('project')} "
              f"/ {r.get('selling_buying_entity')}")
    print(f"  default_project = {s.get('default_project') or '(пусто)'}")
    print(f"  from_number для обзвона = {s.get('retell_default_from_number')}")
