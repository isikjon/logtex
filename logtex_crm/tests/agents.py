# -*- coding: utf-8 -*-
"""Готовность агентов Retell к работе с CRM: поля извлечения и webhook."""
from logtex_crm.api.retell import get_agent, list_agents

# ключи, которые читает наш обработчик звонка
NEEDED = ["caller_name", "company_name", "contact_email", "contact_phone_or_mobile",
          "contact_whatsapp", "interest_level", "call_outcome", "product_request"]


def check():
    agents = list_agents()
    seen = set()
    print("=== агенты Retell ===")
    for row in agents:
        nm = row.get("agent_name")
        if not nm or nm in seen:
            continue
        seen.add(nm)
        # Список отдаёт только имя и код бота — настройки берём отдельным запросом.
        a = get_agent(row.get("agent_id"))
        pcad = [f.get("name") for f in (a.get("post_call_analysis_data") or [])]
        missing = [k for k in NEEDED if k not in pcad]
        hook = a.get("webhook_url") or ""
        ok_hook = "logtex_crm.api.retell.post_call" in hook
        print(f"  {nm}")
        print(f"     полей извлечения: {len(pcad)}"
              + (f", НЕ ХВАТАЕТ: {missing}" if missing else ", все нужные на месте"))
        print(f"     webhook: {'настроен' if ok_hook else ('НЕТ' if not hook else hook[:60])}")
        print(f"     опубликован: {'да' if a.get('is_published') else 'НЕТ (звонки идут по прошлой версии)'}")
