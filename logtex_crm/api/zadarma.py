# -*- coding: utf-8 -*-
"""
Интеграция с Zadarma ATC (ТЗ п.3, 4.1, 4.2).

Endpoints:
  * webhook()        — приём событий PBX (NOTIFY_*), создание/обновление CRM Call Log,
                       матчинг по номеру, автосоздание Lead, привязка записи.
  * click_to_call()  — исходящий звонок из карточки (Zadarma callback API).

Публичный URL webhook (указывается в ЛК Zadarma):
  https://<домен>/api/method/logtex_crm.api.zadarma.webhook

Подпись событий проверяется best-effort (см. _verify_signature) и управляется секретом
zadarma_webhook_secret в настройках. Точную схему подписи для НОТИФИКАЦИЙ стоит сверить с
текущей документацией Zadarma при развёртывании.
"""

import base64
import hashlib
import hmac
from urllib.parse import urlencode

import frappe
import requests

from logtex_crm.api import utils

ZADARMA_API_BASE = "https://api.zadarma.com"
INCOMING_EVENTS = {"NOTIFY_END"}
OUTGOING_EVENTS = {"NOTIFY_OUT_END"}


# --------------------------------------------------------------------------- #
# Webhook
# --------------------------------------------------------------------------- #
@frappe.whitelist(allow_guest=True)
def webhook():
    data = dict(frappe.local.form_dict or {})
    data.pop("cmd", None)

    # 1. Проверка URL при сохранении в ЛК Zadarma (эхо).
    echo = data.get("zd_echo")
    if echo:
        return _raw(echo)

    # 2. Проверка подписи (не фатально при отключённом секрете).
    if not _verify_signature():
        frappe.log_error("Zadarma: подпись не прошла проверку", "logtex_crm: zadarma webhook")
        frappe.local.response["http_status_code"] = 403
        return {"status": "forbidden"}

    event = data.get("event")
    try:
        if event in INCOMING_EVENTS:
            _handle_call_end(data, direction="Incoming")
        elif event in OUTGOING_EVENTS:
            _handle_call_end(data, direction="Outgoing")
        elif event == "NOTIFY_RECORD":
            _handle_record(data)
        # прочие события (START/ANSWER/INTERNAL) не требуют действий
        frappe.db.commit()
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: zadarma handle event")

    return {"status": "ok"}


def _handle_call_end(data, direction):
    """Создать/обновить Call Log, привязать/создать карточку, проставить Project."""
    settings = utils.get_settings()

    pbx_id = data.get("pbx_call_id") or data.get("call_id_with_rec")
    caller = data.get("caller_id")
    did = data.get("called_did") or data.get("destination")
    external = caller if direction == "Incoming" else did
    line_number = did if direction == "Incoming" else (data.get("caller_id") or did)

    # Project/Entity по маппингу номера линии
    number_row = settings.resolve_number_map(line_number)
    project = number_row.project if number_row else settings.get("default_project")
    entity = number_row.selling_buying_entity if number_row else None

    # Привязка к существующей карточке
    party = utils.find_party_by_phone(external)

    # Автосоздание Lead, если карточки нет (только входящие холодные).
    # Недозвон (занято/не ответили) карточку не создаёт.
    answered = _map_disposition(data.get("disposition")) == "Completed"
    if answered and not party["primary_name"] and direction == "Incoming" \
            and settings.get("auto_create_lead_on_call"):
        lead_name = _create_lead(external, project, entity, source="Cold Outreach")
        party["primary_dt"], party["primary_name"] = "CRM Lead", lead_name
        party["lead"] = lead_name

    call_log = _upsert_call_log(
        pbx_id=pbx_id,
        direction=direction,
        from_number=caller,
        to_number=did,
        duration=data.get("duration"),
        status=_map_disposition(data.get("disposition")),
        project=project,
        ref_dt=party["primary_dt"],
        ref_name=party["primary_name"],
    )
    return call_log


def _handle_record(data):
    """Прикрепить URL записи к существующему Call Log (событие приходит отдельно)."""
    pbx_id = data.get("pbx_call_id") or data.get("call_id_with_rec")
    if not pbx_id:
        return
    name = frappe.db.get_value("CRM Call Log", {"id": pbx_id}, "name")
    if not name:
        return
    recording = data.get("call_id_with_rec")
    if recording:
        url = _zadarma_recording_url(recording)
        _set_fields("CRM Call Log", name, {"recording_url": url})


# --------------------------------------------------------------------------- #
# Call Log upsert
# --------------------------------------------------------------------------- #
def _upsert_call_log(pbx_id, direction, from_number, to_number, duration, status,
                     project=None, ref_dt=None, ref_name=None):
    existing = frappe.db.get_value("CRM Call Log", {"id": pbx_id}, "name") if pbx_id else None

    values = {
        "id": pbx_id,
        "from": from_number,
        "to": to_number,
        "type": direction,
        "status": status,
        "duration": _to_int(duration),
        "telephony_medium": "Zadarma",
        # Проект на самом Call Log не храним — он берётся из связанной карточки
        # (custom_nexosz_project на Lead/Deal). Меньше дублей.
    }
    if ref_dt and ref_name:
        values["reference_doctype"] = ref_dt
        values["reference_docname"] = ref_name

    if existing:
        _set_fields("CRM Call Log", existing, values)
        return existing

    doc = frappe.new_doc("CRM Call Log")
    _apply_fields(doc, values)
    # CRM показывает звонки на карточке по дочерней таблице links (Dynamic Link).
    if ref_dt and ref_name:
        doc.append("links", {"link_doctype": ref_dt, "link_name": ref_name})
    doc.flags.ignore_mandatory = True
    doc.insert(ignore_permissions=True)
    return doc.name


def _create_lead(phone, project, entity, source="Cold Outreach"):
    doc = frappe.new_doc("CRM Lead")
    _apply_fields(doc, {
        "lead_name": f"Zadarma {phone}",
        "first_name": f"Lead {phone}",
        "mobile_no": phone,
        "phone": phone,
        # проект = справочник заказчика Nexosz Project (значение из маппинга номера)
        "custom_nexosz_project": project,
        "selling_buying_entity": entity,
        "lead_source_channel": source,
        "account_status": "New Lead",
        "original_number": phone,
        # телефония приходит как гость — назначаем ответственного из настроек
        "responsible_manager": utils.default_manager(),
        "lead_owner": utils.default_manager(),
    })
    doc.flags.ignore_mandatory = True
    doc.insert(ignore_permissions=True)
    if utils.default_manager():
        frappe.db.set_value("CRM Lead", doc.name, "owner", utils.default_manager(),
                            update_modified=False)
    return doc.name


# --------------------------------------------------------------------------- #
# Click-to-call (исходящий из карточки)
# --------------------------------------------------------------------------- #
@frappe.whitelist()
def click_to_call(to_number, from_extension=None):
    """
    Инициировать звонок сотрудник(extension) → клиент через Zadarma callback API.
    Вызывается кнопкой из карточки.
    """
    settings = utils.get_settings()
    if not settings.get("zadarma_enabled"):
        frappe.throw("Zadarma не включён в настройках Logtex CRM")

    params = {"from": from_extension or settings.get("retell_default_from_number") or "",
              "to": to_number}
    resp = _zadarma_api("GET", "/v1/request/callback/", params)
    return resp


# --------------------------------------------------------------------------- #
# Zadarma API helper (подпись запросов)
# --------------------------------------------------------------------------- #
def _zadarma_api(method, path, params=None):
    settings = utils.get_settings()
    # ВАЖНО: ключ — поле типа Password. Обычный .get() вернёт маску "*****",
    # и Zadarma ответит 401. Секреты читаем только через get_password_safe.
    key = settings.get_password_safe("zadarma_api_key")
    secret = settings.get_password_safe("zadarma_api_secret")
    if not (key and secret):
        frappe.throw("Не заданы Zadarma API Key/Secret")

    params = params or {}
    param_str = urlencode(sorted(params.items()))
    sign_source = path + param_str + hashlib.md5(param_str.encode()).hexdigest()
    # Подпись Zadarma: base64 от ШЕСТНАДЦАТЕРИЧНОЙ строки hmac_sha1 (не от сырых байт).
    # Проверено на боевых ключах: с .digest() был 401 Not authorized, с .hexdigest() — 200.
    hex_hmac = hmac.new(secret.encode(), sign_source.encode(), hashlib.sha1).hexdigest()
    signature = base64.b64encode(hex_hmac.encode()).decode()
    headers = {"Authorization": f"{key}:{signature}"}

    url = ZADARMA_API_BASE + path
    if method == "GET":
        r = requests.get(url, params=params, headers=headers, timeout=20)
    else:
        r = requests.post(url, data=params, headers=headers, timeout=20)
    r.raise_for_status()
    return r.json()


def _zadarma_recording_url(call_id_with_rec):
    """Запросить постоянную ссылку на запись у Zadarma."""
    try:
        resp = _zadarma_api("GET", "/v1/pbx/record/request/",
                            {"call_id": call_id_with_rec})
        # Zadarma возвращает {'status':'success','links':[url,...]}
        links = resp.get("links") or []
        return links[0] if links else ""
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: zadarma recording url")
        return ""


# --------------------------------------------------------------------------- #
# Вспомогательное
# --------------------------------------------------------------------------- #
def _verify_signature():
    """
    Best-effort проверка подписи входящего webhook.
    Если zadarma_webhook_secret пуст — проверка отключена (возвращаем True).
    """
    settings = utils.get_settings()
    secret = settings.get_password_safe("zadarma_webhook_secret")
    if not secret:
        return True
    received = frappe.get_request_header("Signature")
    if not received:
        return False
    body = frappe.local.form_dict or {}
    param_str = urlencode(sorted((k, v) for k, v in body.items() if k != "Signature"))
    expected = base64.b64encode(
        hmac.new(secret.encode(), param_str.encode(), hashlib.sha1).digest()
    ).decode()
    return hmac.compare_digest(received, expected)


def _map_disposition(disposition):
    mapping = {
        "answered": "Completed", "cancel": "No Answer", "busy": "Busy",
        "no answer": "No Answer", "failed": "Failed", "no money": "Failed",
    }
    return mapping.get((disposition or "").lower(), "Completed")


def _apply_fields(doc, values):
    meta = frappe.get_meta(doc.doctype)
    for field, value in values.items():
        if value is not None and meta.has_field(field):
            doc.set(field, value)


def _set_fields(doctype, name, values):
    meta = frappe.get_meta(doctype)
    payload = {f: v for f, v in values.items() if v is not None and meta.has_field(f)}
    if payload:
        frappe.db.set_value(doctype, name, payload)


def _to_int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _raw(text):
    """
    Отдать голый текст (для zd_echo — проверки URL в ЛК Zadarma).
    Frappe для binary-ответа ТРЕБУЕТ filename (иначе KeyError). Тело = echo,
    Zadarma при верификации сверяет именно тело ответа.
    """
    frappe.local.response["type"] = "binary"
    frappe.local.response["filename"] = "echo.txt"
    frappe.local.response["filecontent"] = str(text).encode("utf-8")
    frappe.local.response["content_type"] = "text/plain; charset=utf-8"
    return
