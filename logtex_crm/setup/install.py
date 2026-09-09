# -*- coding: utf-8 -*-
"""
Точки входа установки/миграции (регистрируются в hooks.py).

Идемпотентны: безопасно запускать многократно. На каждой `bench migrate` схема
приводится к состоянию, описанному в коде — dev и prod остаются в синхроне.
"""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from logtex_crm.setup.custom_fields import get_custom_fields
from logtex_crm.setup import pipelines
from logtex_crm.setup import pipeline_ui
from logtex_crm.setup import ui_layout
from logtex_crm.setup import tuning


def after_install():
    _run(context="install")


def after_migrate():
    _run(context="migrate")


def _run(context=""):
    frappe.logger("logtex_crm").info(f"logtex_crm setup start ({context})")

    # 1. Кастомные поля из ТЗ.
    # ВАЖНО: update=False — существующие поля НЕ трогаем. Заказчик редактирует списки
    # значений (Project, Type и т.д.) прямо в UI; с update=True каждая миграция
    # затирала бы его правки нашим захардкоженным списком.
    create_custom_fields(get_custom_fields(), update=False)

    # 2. Пайплайны / статусы / источники (best-effort).
    pipelines.setup_pipelines()

    # 3. Единый DocType настроек (секреты интеграций) — создаём пустой singleton.
    _ensure_settings_singleton()

    # 4. Вывести кастомные поля в интерфейс CRM (боковая панель + форма создания).
    try:
        ui_layout.setup_layouts()
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: setup ui layouts")

    # 5. Пайплайны: form-script, фильтрующий статусы по выбранному Pipeline.
    try:
        pipeline_ui.setup_pipeline_ui()
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: setup pipeline ui")

    # 6. Разрешить Zadarma/Retell как telephony_medium у CRM Call Log.
    try:
        tuning.ensure_telephony_mediums()
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: telephony mediums")

    # 7. Раздел «Logtex CRM» в меню админки: Quote Request, обзвон, дубли, настройки.
    #    Без него эти сущности доступны только по прямой ссылке и «не находятся».
    try:
        from logtex_crm.setup import workspace
        workspace.setup_workspace()
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: setup workspace")

    # 8. Свои кнопки в интерфейсе CRM (админские кнопки там не показываются).
    try:
        from logtex_crm.setup import crm_actions
        crm_actions.setup_actions()
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: setup crm actions")

    # 9. Подписи наших полей — на английском, как в остальном интерфейсе CRM.
    try:
        from logtex_crm.setup import relabel
        relabel.run()
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: relabel fields")

    frappe.db.commit()
    frappe.logger("logtex_crm").info(f"logtex_crm setup done ({context})")


def _ensure_settings_singleton():
    if not frappe.db.exists("DocType", "Logtex CRM Settings"):
        return
    if not frappe.db.exists("Logtex CRM Settings", "Logtex CRM Settings"):
        try:
            doc = frappe.new_doc("Logtex CRM Settings")
            doc.flags.ignore_mandatory = True
            doc.insert(ignore_permissions=True)
        except Exception:
            frappe.log_error(frappe.get_traceback(), "logtex_crm: init settings singleton")
