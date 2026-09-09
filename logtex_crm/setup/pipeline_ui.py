# -*- coding: utf-8 -*-
"""
Полноценные пайплайны + САМОСТОЯТЕЛЬНОЕ редактирование заказчиком.

При выборе Pipeline в карточке список Status показывает только стадии этого
пайплайна (ТЗ, раздел «Pipelines»).

Как это работает во Frappe CRM:
  * фронтенд (Deal.vue/Lead.vue) берёт `document.statuses` и, если массив непустой,
    фильтрует по нему выпадающий список статусов;
  * `document.statuses` заполняется из form-script (ES-класс в DocType `CRM Form Script`).

ИСТОЧНИК ПРАВДЫ — поле `pipeline` на записях CRM Deal Status / CRM Lead Status.
Заказчик правит его в интерфейсе (Desk): открывает статус, вписывает имя пайплайна
(несколько — через запятую). doc_event на статусе пересобирает form-script автоматически,
поэтому код и интерфейс не разъезжаются, и никакой правки Python не требуется.

Запуск вручную:
  bench --site <site> execute logtex_crm.setup.pipeline_ui.setup_pipeline_ui
"""

import json

import frappe

from logtex_crm.setup.pipelines import PIPELINES

SCRIPT_NAME = "Logtex — статусы по пайплайну"            # Deal
SCRIPT_NAME_LEAD = "Logtex — статусы по пайплайну (Lead)"  # Lead
DEAL_STATUS_DT = "CRM Deal Status"
LEAD_STATUS_DT = "CRM Lead Status"

# 4 канонических пайплайна из ТЗ (для подсказки в поле и валидации ввода).
PIPELINE_NAMES = [
    "Sales (AMWALS)",
    "Sourcing / Procurement (AMWALS)",
    "Alpha (DTC)",
    "Strategic Sourcing Services",
]

# Первичная разметка стадий «до сделки» на ЛИДЕ (сидим один раз, дальше правит заказчик).
LEAD_PIPELINE_STAGES = {
    "Sales (AMWALS)": ["New Lead", "Qualified"],
    "Sourcing / Procurement (AMWALS)": ["Initial Contact", "Quote/Sample Requested"],
    "Alpha (DTC)": ["Lead Captured", "Email/Content Nurturing"],
    "Strategic Sourcing Services": ["Intake", "Scoping"],
}

_FIELD_DESC = (
    "Пайплайн(ы), к которым относится этот статус. Если несколько — через запятую.<br>"
    "Допустимые названия: " + "; ".join(PIPELINE_NAMES) + ".<br>"
    "Порядок стадий внутри пайплайна берётся из поля Position."
)


# --------------------------------------------------------------------------- #
# Публичные точки входа
# --------------------------------------------------------------------------- #
def setup_pipeline_ui():
    """Полная инициализация (идемпотентно): поле + первичная разметка + скрипты."""
    ensure_pipeline_field(DEAL_STATUS_DT)
    ensure_pipeline_field(LEAD_STATUS_DT)
    _seed_tags_if_empty(DEAL_STATUS_DT, _stage_owners(PIPELINES))
    _seed_tags_if_empty(LEAD_STATUS_DT, _stage_owners(LEAD_PIPELINE_STAGES))
    _regen_scripts()
    frappe.db.commit()
    print("pipeline UI: data-driven OK (Deal + Lead)")


def regenerate(doc=None, method=None):
    """doc_event на CRM Deal/Lead Status: пересобрать form-script из тегов пайплайна."""
    try:
        _regen_scripts()
        frappe.db.commit()
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: pipeline regenerate")


# --------------------------------------------------------------------------- #
# Поле `pipeline` на статусах (редактируемое заказчиком)
# --------------------------------------------------------------------------- #
def ensure_pipeline_field(status_dt):
    if not frappe.db.exists("DocType", status_dt):
        return
    existing = frappe.db.get_value("Custom Field", {"dt": status_dt, "fieldname": "pipeline"},
                                   "name")
    props = {
        "label": "Pipeline",
        "fieldtype": "Data",
        "description": _FIELD_DESC,
        "in_list_view": 1,
        "in_standard_filter": 1,
        # Заказчик управляет пайплайнами сам — поле обязано быть редактируемым.
        # Раньше оно было справочным (read_only) и правку блокировало.
        "read_only": 0,
    }
    if existing:
        frappe.db.set_value("Custom Field", existing, props, update_modified=False)
    else:
        from frappe.custom.doctype.custom_field.custom_field import create_custom_field
        create_custom_field(status_dt, dict(fieldname="pipeline", **props))


# --------------------------------------------------------------------------- #
# Разметка стадий пайплайнами
# --------------------------------------------------------------------------- #
def _stage_owners(mapping):
    """{стадия: [пайплайны]} из {пайплайн: [стадии]}."""
    owners = {}
    for pipeline, stages in mapping.items():
        for stage in stages:
            owners.setdefault(stage, [])
            if pipeline not in owners[stage]:
                owners[stage].append(pipeline)
    return owners


def _seed_tags_if_empty(status_dt, stage_owners):
    """Проставить pipeline ТОЛЬКО там, где он ещё пуст (чтобы не затирать правки заказчика)."""
    for stage, pipelines in stage_owners.items():
        if not frappe.db.exists(status_dt, stage):
            continue
        current = frappe.db.get_value(status_dt, stage, "pipeline")
        if current:
            continue
        frappe.db.set_value(status_dt, stage, "pipeline", ", ".join(pipelines),
                            update_modified=False)


def _pipeline_map_from_db(status_dt):
    """{пайплайн: [стадии по порядку position]} — из тегов на записях статусов."""
    rows = frappe.get_all(status_dt, fields=["name", "pipeline", "position"],
                          order_by="position asc, name asc")
    result = {}
    for r in rows:
        if not r.get("pipeline"):
            continue
        for p in [x.strip() for x in r.pipeline.split(",") if x.strip()]:
            result.setdefault(p, []).append(r.name)
    return result


# --------------------------------------------------------------------------- #
# Генерация form-script
# --------------------------------------------------------------------------- #
def _regen_scripts():
    _upsert_form_script(SCRIPT_NAME, "CRM Deal",
                        _build_script("CRMDeal", _pipeline_map_from_db(DEAL_STATUS_DT)))
    _upsert_form_script(SCRIPT_NAME_LEAD, "CRM Lead",
                        _build_script("CRMLead", _pipeline_map_from_db(LEAD_STATUS_DT)))
    frappe.clear_cache()


def _build_script(class_name, stages_map):
    """Собирает JS-класс с картой «пайплайн -> список стадий»."""
    mapping_json = json.dumps(stages_map, ensure_ascii=False, indent=2)

    # ВАЖНО: без ключевого слова `export`. Скрипты из DocType `CRM Form Script`
    # выполняются через `new Function(...)`, а не как ES-модуль, поэтому `export`
    # роняет весь скрипт с SyntaxError: Unexpected token 'export'.
    return f"""// Сгенерировано logtex_crm из тегов пайплайна на статусах.
// Пересобирается автоматически при правке поля Pipeline у CRM Deal/Lead Status.
const PIPELINE_STAGES = {mapping_json};

class {class_name} {{
  onRender() {{
    this.applyPipelineStatuses();
  }}

  pipeline() {{
    this.applyPipelineStatuses();
  }}

  applyPipelineStatuses() {{
    const selected = this.doc?.pipeline;
    const stages = selected ? PIPELINE_STAGES[selected] : null;
    // пустой массив = показать все статусы (пайплайн не выбран)
    this.statuses = Array.isArray(stages) ? stages.slice() : [];
  }}
}}
"""


def _upsert_form_script(name, dt, script):
    if not frappe.db.exists("DocType", "CRM Form Script"):
        frappe.logger("logtex_crm").info("CRM Form Script не найден — пропускаю")
        return

    existing = frappe.db.get_value(
        "CRM Form Script", {"dt": dt, "name": name}, "name"
    ) or frappe.db.get_value("CRM Form Script", name, "name")

    if existing:
        doc = frappe.get_doc("CRM Form Script", existing)
    else:
        doc = frappe.new_doc("CRM Form Script")
        doc.name = name

    doc.dt = dt
    doc.view = "Form"
    doc.enabled = 1
    if doc.meta.has_field("is_standard"):
        doc.is_standard = 0
    doc.script = script

    doc.flags.ignore_mandatory = True
    if existing:
        doc.save(ignore_permissions=True)
    else:
        doc.insert(ignore_permissions=True)
