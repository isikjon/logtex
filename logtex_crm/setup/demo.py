# -*- coding: utf-8 -*-
"""
Демо-данные для проверки сценариев.
Запуск:  bench --site <site> execute logtex_crm.setup.demo.seed_demo
Идемпотентно (перезатирает прошлые демо-записи по маркеру campaign_source).
"""
import frappe

MARK = "demo_seed_2026"


def seed_demo():
    # Идемпотентность: снести прошлые демо-записи
    for dt in ("Call Campaign", "CRM Lead"):
        for name in frappe.get_all(dt, filters={"campaign_source": MARK}, pluck="name"):
            frappe.delete_doc(dt, name, force=1, ignore_permissions=True)

    country = "Russia" if frappe.db.exists("Country", "Russia") else None

    # 1) Демо-лид с заполненными кастомными полями
    lead = frappe.new_doc("CRM Lead")
    lead.update({
        "first_name": "Иван",
        "last_name": "Петров",
        "lead_name": "Ягодный Мир (demo)",
        "organization": "ООО «Ягодный Мир»",
        "email": "demo@yagodnymir.example",
        "mobile_no": "+79161234567",
        "phone": "+79161234567",
        "custom_nexosz_project": "Amwals",
        "pipeline": "Sales (AMWALS)",
        "account_status": "New Lead",
        "lead_source_channel": "Outbound AI Call",
        "counterparty_type": "Customer",
        "business_field": "Distributor",
        "selling_buying_entity": "AMWALS",
        "product_category": "Berries",
        "region": "Europe",
        "interest_level": "High",
        "interest_summary": "Ищет поставщика замороженной малины, ~5 т/мес",
        "responsible_manager": "Administrator",
        "campaign_source": MARK,
    })
    if country:
        lead.country = country
    lead.flags.ignore_mandatory = True
    lead.insert(ignore_permissions=True)

    # 2) Демо-кампания обзвона (Draft — не запускаем без ключей Retell)
    camp = frappe.new_doc("Call Campaign")
    camp.update({
        "campaign_name": "Demo обзвон — Сербия (малина)",
        "project": "Amwals",
        "campaign_source": MARK,
        "from_number": "+48000000000",
        "status": "Draft",
        "description": "Демо-кампания для проверки UI обзвона. Не запускать без ключей Retell.",
    })
    camp.append("leads", {"phone": "+381601111111", "lead_name": "Supplier A (Serbia)"})
    camp.append("leads", {"phone": "+381602222222", "lead_name": "Supplier B (Serbia)"})
    camp.append("leads", {
        "phone": "+79161234567", "lead_name": "Ягодный Мир",
        "reference_doctype": "CRM Lead", "reference_docname": lead.name,
    })
    camp.flags.ignore_mandatory = True
    camp.insert(ignore_permissions=True)

    frappe.db.commit()
    print("DEMO_LEAD=" + lead.name)
    print("DEMO_CAMPAIGN=" + camp.name)
    print("CAMPAIGN_LEADS=" + str(len(camp.leads)))
    return {"lead": lead.name, "campaign": camp.name, "leads": len(camp.leads)}
