# -*- coding: utf-8 -*-
"""
Интеграция с Retell AI (ТЗ п.4.3, 5, 7).

Endpoints / функции:
  * post_call()              — webhook post-call: Сценарий 1 (новый номер) / Сценарий 2 (существующий).
  * create_batch_call(name)  — запуск исходящего обзвона по Call Campaign (Retell Batch Call API).
  * reconcile_running_campaigns() — подстраховка синка статусов (scheduler).

Публичный URL webhook (указывается в Retell dashboard):
  https://<домен>/api/method/logtex_crm.api.retell.post_call

Подпись webhook проверяется best-effort (retell_webhook_secret). На боевом лучше использовать
официальную Retell.verify() из их SDK — оставлен хук в _verify_signature().
"""

import hashlib
import hmac
import json

import frappe
import requests

from logtex_crm.api import utils

RETELL_API_BASE = "https://api.retellai.com"
# Размер страницы для списочных методов (v2/v3): максимум у Retell — 1000.
RETELL_LIST_PAGE_SIZE = 200

# Значения interest_level от бота → значения нашего Select.
_INTEREST_MAP = {
    "high": "High", "middle": "Middle", "medium": "Middle", "low": "Low",
    "not relevant": "Not relevant", "refusal": "Refusal", "none": "Not relevant",
}


# --------------------------------------------------------------------------- #
# Webhook: post-call
# --------------------------------------------------------------------------- #
@frappe.whitelist(allow_guest=True)
def post_call():
    raw = frappe.request.get_data() if frappe.request else b""
    if not _verify_signature(raw):
        frappe.log_error("Retell: подпись не прошла проверку", "logtex_crm: retell webhook")
        frappe.local.response["http_status_code"] = 403
        return {"status": "forbidden"}

    try:
        payload = json.loads(raw or b"{}")
    except Exception:
        payload = dict(frappe.local.form_dict or {})

    event = payload.get("event")
    call = payload.get("call") or {}

    # Обрабатываем ТОЛЬКО call_analyzed — именно в нём итоговые данные, summary и
    # транскрипт. call_ended приходит раньше и без анализа; если его тоже обрабатывать,
    # получаем дубль Call Log и пустую карточку. Прочие события игнорируем.
    if event != "call_analyzed":
        return {"status": "ignored", "event": event}

    try:
        _process_post_call(call)
        frappe.db.commit()
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: retell post_call")
        return {"status": "error"}

    return {"status": "ok"}


def _process_post_call(call):
    call_id = call.get("call_id")

    # Идемпотентность: этот звонок уже обработан (повтор webhook) — только медиа.
    if call_id and frappe.db.exists("CRM Call Log", {"retell_call_id": call_id}):
        _update_call_log_media(call)
        return

    agent_id = call.get("agent_id")
    direction = (call.get("direction") or "").lower()
    from_number = call.get("from_number")
    to_number = call.get("to_number")
    # Внешний (клиентский) номер: для inbound это from_number, для outbound — to_number.
    external = from_number if direction == "inbound" else to_number

    analysis = call.get("call_analysis") or {}
    data = analysis.get("custom_analysis_data") or {}
    summary = analysis.get("call_summary") or data.get("call_purpose_summary")

    # Разговора не было: занято, не ответили, номер недоступен. Такой звонок
    # фиксируем в журнале с причиной, но карточку НЕ создаём — иначе база
    # засоряется лидами по номерам, до которых так и не дозвонились.
    if (call.get("call_status") or "").lower() == "not_connected":
        _create_call_log(call, external, direction, call_id, agent_id,
                         data.get("call_outcome"), None, None)
        return

    party = utils.find_party_by_phone(external)
    primary_dt, primary_name = party["primary_dt"], party["primary_name"]

    # Скелет — это карточка, которую только что автосоздала телефония (имя-заглушка
    # «Lead +...»). Такую заполняем каноном (реальных данных ещё нет, терять нечего).
    real_existing = bool(primary_name) and not _is_skeleton(primary_dt, primary_name)

    if real_existing:
        # Сценарий 2: реальный существующий контакт → теневые Bot Suggested + ревью.
        _apply_scenario_existing(party, call, data, summary, call_id, agent_id)
        target_dt, target_name = primary_dt, primary_name
    else:
        # Нет карточки ИЛИ авто-скелет → заполняем канон + summary/transcript.
        target_dt, target_name = _fill_lead(party, external, call, data, summary,
                                             call_id, agent_id)

    # Сначала создаём Call Log (нужно его имя), затем Заметку с Summary+Транскриптом,
    # привязанную к самому звонку — читается прямо в окне звонка.
    log_name = _create_call_log(call, external, direction, call_id, agent_id,
                                data.get("call_outcome"), target_dt, target_name)
    if log_name:
        note_name = _add_call_note(target_dt, target_name, log_name, summary,
                                   call.get("transcript"), external=external,
                                   direction=direction)
        if note_name:
            frappe.db.set_value("CRM Call Log", log_name, "note", note_name,
                                update_modified=False)
        # запись кладём к себе — иначе плеер в карточке звонка не запускается
        store_recording(log_name, call.get("recording_url"))

    # Summary и расшифровка дублируются в карточку клиента — чтобы читать
    # прямо там, не открывая звонок (запрос заказчика).
    _set(target_dt, target_name, {
        "bot_call_summary": summary,
        "bot_call_transcript": call.get("transcript"),
    })

    # Quote Request — при ЛЮБОМ явном запросе товара/услуги (и от нового контакта тоже,
    # иначе горячий запрос от новичка просто терялся).
    _maybe_create_quote_request(party, data, call_id, target_dt, target_name,
                                log_name=log_name, external=external)


def _is_skeleton(dt, name):
    """Карточка-заглушка, автосозданная телефонией (не реальный контакт)."""
    if dt != "CRM Lead" or not name:
        return False
    fn = frappe.db.get_value(dt, name, "first_name") or ""
    return fn.startswith(("Lead ", "Zadarma ", "Retell "))


# Компании самих ботов — бот представляется «Kate from Haba Foods», и LLM ошибочно
# берёт это как компанию клиента. Отсекаем, чтобы всем не проставлялось Haba Foods.
# Причины завершения звонка от Retell — человеческим языком.
_END_REASON_RU = {
    "user_hangup": "Клиент положил трубку",
    "agent_hangup": "Бот завершил разговор",
    "call_transfer": "Переведён на человека",
    "voicemail_reached": "Автоответчик",
    "inactivity": "Молчание в линии",
    "max_duration_reached": "Достигнут лимит длительности",
    "dial_busy": "Занято",
    "dial_no_answer": "Не ответили",
    "dial_failed": "Дозвон не удался",
    "invalid_destination": "Неверный номер",
    "telephony_provider_permission_denied": "Оператор отклонил вызов",
    "telephony_provider_unavailable": "Оператор недоступен",
    "no_valid_payment": "Проблема с оплатой Retell",
    "concurrency_limit_reached": "Превышен лимит одновременных звонков",
    "error_llm_websocket_open": "Сбой на стороне бота",
    "error_frontend_corrupted_payload": "Сбой соединения",
    "error_asr": "Сбой распознавания речи",
    "error_retell": "Внутренняя ошибка Retell",
    "registered_call_timeout": "Истекло время ожидания",
}

_SESSION_RU = {
    "ended": "Разговор состоялся",
    "not_connected": "Не дозвонились",
    "ongoing": "Идёт разговор",
    "error": "Ошибка звонка",
    "registered": "Звонок создан",
}

_OWN_COMPANIES = ("haba", "amwals")

# Имена, которыми представляется сам бот («My name is Kate»). LLM иногда
# записывает их как имя звонящего — особенно на коротких звонках, где клиент
# ничего не сказал. Отсекаем, но только если больше никаких контактов не назвали.
_OWN_AGENT_NAMES = ("kate",)


def _is_agent_name(value):
    return bool(value) and str(value).strip().lower() in _OWN_AGENT_NAMES


def _clean_company(value):
    # None  → бот ничего не сказал про компанию → поле НЕ трогаем (skip в _set/_apply)
    # ""    → бот назвал СВОЮ же компанию (Haba/Amwals) → активно ОЧИЩАЕМ поле
    # value → реальная компания клиента
    if not value:
        return None
    low = str(value).strip().lower()
    if any(own in low for own in _OWN_COMPANIES):
        return ""
    return value


def _card_label(dt, name):
    """(человек, компания) для подписи звонка на карточке."""
    person = company = ""
    try:
        if dt == "CRM Lead":
            d = frappe.db.get_value(dt, name,
                                    ["lead_name", "first_name", "organization"], as_dict=True) or {}
            person = d.get("lead_name") or d.get("first_name") or ""
            company = d.get("organization") or ""
        elif dt == "CRM Deal":
            company = frappe.db.get_value(dt, name, "organization") or ""
        elif dt == "Contact":
            d = frappe.db.get_value(dt, name,
                                    ["first_name", "last_name", "company_name"], as_dict=True) or {}
            person = " ".join(x for x in [d.get("first_name"), d.get("last_name")] if x)
            company = d.get("company_name") or ""
        elif dt == "CRM Organization":
            company = frappe.db.get_value(dt, name, "organization_name") or name
    except Exception:
        pass
    return person, company


def _add_call_note(card_dt, card_name, log_name, summary, transcript,
                   external=None, direction=None):
    """Заметка со Summary и транскриптом. Привязываем её к САМОМУ звонку
    (reference = CRM Call Log), чтобы Summary и Транскрипт читались прямо в окне
    звонка и НЕ засоряли вкладку Notes у лида (там на 30-50 звонков это нечитаемо).
    Заголовок/шапку берём с карточки (номер/контакт/компания). Возвращает имя заметки."""
    if not log_name or not (summary or transcript):
        return None
    try:
        person, company = _card_label(card_dt, card_name)
        arrow = "входящий" if (direction or "").lower() == "inbound" else "исходящий"
        who = " · ".join(x for x in [person, company] if x)
        when = frappe.utils.now_datetime().strftime("%d.%m.%Y %H:%M")

        head = [f"<b>{arrow.capitalize()} звонок</b>"]
        if external:
            head.append("Номер: " + frappe.utils.escape_html(external))
        if person:
            head.append("Контакт: " + frappe.utils.escape_html(person))
        if company:
            head.append("Компания: " + frappe.utils.escape_html(company))
        parts = ["<br>".join(head)]
        if summary:
            parts.append("<b>Summary</b><br>" + frappe.utils.escape_html(summary))
        if transcript:
            parts.append("<b>Транскрипт</b><br>"
                         + frappe.utils.escape_html(transcript).replace("\n", "<br>"))

        note = frappe.new_doc("FCRM Note")
        title_bits = [b for b in [external, who] if b]
        note.title = ("Звонок " + " · ".join(title_bits) + " · " + when) if title_bits \
            else "Звонок " + when
        note.content = "<br><br>".join(parts)
        if note.meta.has_field("reference_doctype"):
            note.reference_doctype = "CRM Call Log"
            note.reference_docname = log_name
        note.flags.ignore_mandatory = True
        note.insert(ignore_permissions=True)
        return note.name
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: add call note")
        return None


# --------------------------------------------------------------------------- #
# Заполнение канона: новый лид ИЛИ авто-скелет (данные бота пишем напрямую)
# --------------------------------------------------------------------------- #
def _fill_lead(party, external, call, data, summary, call_id, agent_id):
    settings = utils.get_settings()
    line = call.get("to_number") if (call.get("direction") or "").lower() == "inbound" \
        else call.get("from_number")
    number_row = settings.resolve_number_map(line)
    project = number_row.project if number_row else settings.get("default_project")

    name = data.get("caller_name")
    whatsapp = data.get("contact_whatsapp") or data.get("contact_phone_or_mobile")
    # summary/transcript кладём ВСЕГДА, даже если структурных полей бот не извлёк.
    notes = _compose_notes(data) or summary

    values = {
        "organization": _clean_company(data.get("company_name")),
        "email": data.get("contact_email"),
        "mobile_no": data.get("contact_phone_or_mobile"),
        "whatsapp_no": whatsapp,
        "custom_nexosz_project": project,
        "counterparty_type": _valid_select("CRM Lead", "counterparty_type",
                                            data.get("counterparty_role")),
        "interest_level": _map_interest(data.get("interest_level")),
        "interest_summary": data.get("call_purpose_summary"),
        "campaign_source": data.get("lead_source_tag"),
        "call_outcome": _valid_select("CRM Lead", "call_outcome", data.get("call_outcome")),
        "bot_call_summary": summary,
        "client_notes": notes,
        "retell_call_id": call_id,
        "retell_agent_id": agent_id,
    }
    if name:
        values["first_name"] = name
        values["lead_name"] = name

    existing = party.get("lead") if party else None
    if existing:
        # обновляем автосозданный скелет — _apply не трогает поля со значением None
        doc = frappe.get_doc("CRM Lead", existing)
        _apply(doc, values)
        doc.flags.ignore_mandatory = True
        doc.save(ignore_permissions=True)
        return "CRM Lead", existing

    doc = frappe.new_doc("CRM Lead")
    _apply(doc, {
        **values,
        "first_name": name or f"Lead {external}",
        "lead_name": name or f"Lead {external}",
        "mobile_no": data.get("contact_phone_or_mobile") or external,
        "phone": external,
        "lead_source_channel": "Outbound AI Call",
        "account_status": "New Lead",
        # номер, по которому реально звонили. Имя лида бот потом заменит
        # на имя человека, и без этого поля исходный номер терялся.
        "original_number": external,
        # без этого лид остаётся на Guest: телефония приходит как гость
        "responsible_manager": utils.default_manager(),
        "lead_owner": utils.default_manager(),
    })
    doc.flags.ignore_mandatory = True
    doc.insert(ignore_permissions=True)
    if utils.default_manager():
        frappe.db.set_value("CRM Lead", doc.name, "owner", utils.default_manager(),
                            update_modified=False)
    return "CRM Lead", doc.name


def _valid_select(dt, field, value):
    """Вернуть значение только если оно входит в опции Select-поля (иначе None)."""
    if not value:
        return None
    try:
        df = frappe.get_meta(dt).get_field(field)
        if df and df.fieldtype == "Select" and df.options:
            allowed = [o.strip() for o in df.options.split("\n") if o.strip()]
            return value if value in allowed else None
    except Exception:
        return None
    return value


# --------------------------------------------------------------------------- #
# Сценарий 2 — существующий контакт (теневые поля + ревью + уведомление)
# --------------------------------------------------------------------------- #
def _apply_scenario_existing(party, call, data, summary, call_id, agent_id):
    target_dt, target_name = party["primary_dt"], party["primary_name"]

    values = {
        "bot_suggested_contact_name": data.get("caller_name"),
        "bot_suggested_company": _clean_company(data.get("company_name")),
        "bot_suggested_email": data.get("contact_email"),
        "bot_suggested_mobile": data.get("contact_whatsapp") or data.get("contact_phone_or_mobile"),
        "bot_call_summary": summary,
        "bot_review_status": "Не проверено",
        # Interest Level боту заполнять разрешено (это не идентификационные данные).
        "interest_level": _map_interest(data.get("interest_level")),
        "call_outcome": _valid_select(target_dt, "call_outcome", data.get("call_outcome")),
        "retell_call_id": call_id,
        "retell_agent_id": agent_id,
    }
    _set(target_dt, target_name, values)

    # История: каждый звонок отдельной строкой, чтобы повторный звонок НЕ затирал
    # непроверенные данные предыдущего (поля выше показывают только последний).
    _append_suggestion(target_dt, target_name, data, summary, call_id)

    # Уведомление ответственному менеджеру (ТЗ: ToDo при Bot Review Status = Не проверено).
    utils.notify_manager(
        target_dt, target_name,
        subject=f"Бот оставил данные на проверку: {target_name}",
        message=(summary or "Retell заполнил Bot Suggested-поля. Проверьте и подтвердите/отклоните."),
    )


def _append_suggestion(dt, name, data, summary, call_id):
    """Добавить строку в историю предложений бота на карточке.

    Пустые звонки (клиент ничего не сказал) в историю не пишем — иначе она
    забивается строками без данных и в ней невозможно работать.
    """
    caller = data.get("caller_name")
    email = data.get("contact_email")
    phone = data.get("contact_whatsapp") or data.get("contact_phone_or_mobile")
    if _is_agent_name(caller) and not (email or phone):
        caller = None          # это имя бота, а не клиента
    if not any([caller, email, phone]):
        return                 # опознать собеседника нечем — строку не создаём
    try:
        meta = frappe.get_meta(dt)
        if not meta.has_field("bot_suggestions"):
            return
        doc = frappe.get_doc(dt, name)
        # повторный webhook по тому же звонку не должен дублировать строку
        for row in (doc.get("bot_suggestions") or []):
            if call_id and row.get("source_call") == call_id:
                return
        doc.append("bot_suggestions", {
            "call_datetime": frappe.utils.now_datetime(),
            "caller_name": caller,
            "caller_company": _clean_company(data.get("company_name")) or None,
            "caller_email": email,
            "caller_mobile": phone,
            "call_summary": summary,
            "review_status": "Не проверено",
            "source_call": call_id if frappe.db.exists("CRM Call Log", call_id) else None,
        })
        doc.flags.ignore_mandatory = True
        doc.save(ignore_permissions=True)
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: append bot suggestion")


# --------------------------------------------------------------------------- #
# Quote Request (ТЗ п.7)
# --------------------------------------------------------------------------- #
def _maybe_create_quote_request(party, data, call_id, ref_dt, ref_name, log_name=None,
                                external=None):
    requested = data.get("product_request") or data.get("requested_product")
    if not requested:
        return
    # идемпотентность: повторный webhook не должен плодить запросы
    if call_id and frappe.db.exists("Quote Request", {"source_retell_call_id": call_id}):
        return
    try:
        doc = frappe.new_doc("Quote Request")
        _apply(doc, {
            "status": "Новый запрос",
            "requested_product_text": requested,
            "contact": party.get("contact"),
            "organization": _org_of(party),
            # холодный обзвон: компании и контакта ещё нет, но есть лид и номер —
            # без них запрос невозможно было опознать в списке
            "lead": (ref_name if ref_dt == "CRM Lead" else party.get("lead")),
            "caller_phone": (data.get("contact_phone_or_mobile") or external),
            "caller_whatsapp": data.get("contact_whatsapp"),
            "caller_name": data.get("caller_name"),
            "caller_email": data.get("contact_email"),
            "source_call": log_name,
            "source_retell_call_id": call_id,
            "notes": data.get("call_purpose_summary") or data.get("additional_questions"),
            "product_category": _valid_select("Quote Request", "product_category",
                                              data.get("product_category")),
        })
        # Ответственный и проект тянем с карточки, к которой относится звонок,
        # а если там пусто — с карточки компании. Иначе запрос повисает «ничей»
        # и не находится по фильтру проекта.
        if ref_dt and ref_name:
            meta = frappe.get_meta(ref_dt)
            manager = frappe.db.get_value(ref_dt, ref_name, "responsible_manager") \
                if meta.has_field("responsible_manager") else None
            project = frappe.db.get_value(ref_dt, ref_name, "custom_nexosz_project") \
                if meta.has_field("custom_nexosz_project") else None
            org = doc.get("organization")
            if org and frappe.db.exists("CRM Organization", org):
                manager = manager or frappe.db.get_value("CRM Organization", org,
                                                         "responsible_manager")
                project = project or frappe.db.get_value("CRM Organization", org,
                                                         "custom_nexosz_project")
            manager = manager or utils.default_manager()
            if manager and doc.meta.has_field("responsible_manager"):
                doc.responsible_manager = manager
            if project and doc.meta.has_field("project"):
                doc.project = project
        doc.flags.ignore_mandatory = True
        doc.insert(ignore_permissions=True)
        utils.notify_manager(
            "Quote Request", doc.name,
            subject=f"Новый Quote Request от {ref_name}",
            message=f"Запрошено: {requested}",
        )
        # если включена настройка — сразу превращаем запрос в сделку
        from logtex_crm.logtex_crm.doctype.quote_request.quote_request import (
            auto_convert_if_enabled)
        auto_convert_if_enabled(doc.name)
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: create quote request")


# --------------------------------------------------------------------------- #
# Call Log
# --------------------------------------------------------------------------- #
def _create_call_log(call, external, direction, call_id, agent_id, outcome, ref_dt, ref_name):
    # уже есть (по retell_call_id или по имени=id) — только обновим медиа, не дублируем
    if call_id and (frappe.db.exists("CRM Call Log", {"retell_call_id": call_id})
                    or frappe.db.exists("CRM Call Log", call_id)):
        _update_call_log_media(call)
        return frappe.db.get_value("CRM Call Log", {"retell_call_id": call_id}, "name")
    rec = call.get("recording_url")
    doc = frappe.new_doc("CRM Call Log")
    _apply(doc, {
        "id": call_id,
        "from": call.get("from_number"),
        "to": call.get("to_number"),
        "type": "Incoming" if direction == "inbound" else "Outgoing",
        "status": ("No Answer"
                   if (call.get("call_status") or "").lower() == "not_connected"
                   else "Completed"),
        "duration": _duration(call),
        "telephony_medium": "Retell",
        "recording_url": rec,
        # плеер в окне звонка проигрывает именно recording_url_path — кладём туда ссылку,
        # иначе кнопка воспроизведения неактивна.
        "recording_url_path": rec,
        "transcript": call.get("transcript"),
        "call_outcome": _valid_select("CRM Call Log", "call_outcome", outcome),
        # почему звонок завершился и чем закончился — видно прямо в журнале
        "call_end_reason": _END_REASON_RU.get(call.get("disconnection_reason"),
                                              call.get("disconnection_reason")),
        "session_outcome": _SESSION_RU.get((call.get("call_status") or "").lower(),
                                           call.get("call_status")),
        "retell_call_id": call_id,
        "retell_agent_id": agent_id,
        "reference_doctype": ref_dt,
        "reference_docname": ref_name,
    })
    # Frappe CRM показывает звонки на карточке по дочерней таблице links (Dynamic Link),
    # а не по reference_docname — поэтому заполняем и её.
    if ref_dt and ref_name:
        doc.append("links", {"link_doctype": ref_dt, "link_name": ref_name})
    doc.flags.ignore_mandatory = True
    try:
        doc.insert(ignore_permissions=True)
        return doc.name
    except frappe.DuplicateEntryError:
        # гонка двух webhook — второй просто дообновит медиа
        _update_call_log_media(call)
        return frappe.db.get_value("CRM Call Log", {"retell_call_id": call_id}, "name")


def store_recording(log_name, url=None):
    """
    Скачать запись разговора к себе и отдавать её с нашего домена.

    Зачем: Retell отдаёт файл с чужого CDN и с типом application/octet-stream,
    из-за чего встроенный плеер в карточке звонка не запускается (кнопка неактивна).
    Локальный файл отдаётся с правильным типом audio/wav и не зависит от того,
    как долго живёт ссылка на стороне Retell.
    """
    if not frappe.db.exists("CRM Call Log", log_name):
        return None
    url = url or frappe.db.get_value("CRM Call Log", log_name, "recording_url")
    if not url or str(url).startswith("/"):
        return None
    # уже сохраняли?
    existing = frappe.db.get_value("File", {"attached_to_doctype": "CRM Call Log",
                                            "attached_to_name": log_name}, "file_url")
    if existing:
        frappe.db.set_value("CRM Call Log", log_name, "recording_url_path", existing,
                            update_modified=False)
        return existing
    try:
        resp = requests.get(url, timeout=120)
        if resp.status_code != 200 or not resp.content:
            # запись недоступна (ссылка протухла/битый URL) — это не повод
            # засорять журнал ошибок, просто оставляем внешнюю ссылку
            return None
        f = frappe.get_doc({
            "doctype": "File",
            "file_name": f"call-{log_name}.wav",
            "attached_to_doctype": "CRM Call Log",
            "attached_to_name": log_name,
            "content": resp.content,
            "decode": False,
            "is_private": 1,
        })
        f.flags.ignore_permissions = True
        f.insert(ignore_permissions=True)
        frappe.db.set_value("CRM Call Log", log_name, "recording_url_path", f.file_url,
                            update_modified=False)
        return f.file_url
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: store recording")
        return None


def _update_call_log_media(call):
    """Догрузить запись/транскрипт в уже созданный Call Log (повторный webhook)."""
    call_id = call.get("call_id")
    name = frappe.db.get_value("CRM Call Log", {"retell_call_id": call_id}, "name")
    if not name:
        return
    rec = call.get("recording_url")
    _set("CRM Call Log", name, {
        "recording_url": rec,
        "recording_url_path": rec,
        "transcript": call.get("transcript"),
    })


# --------------------------------------------------------------------------- #
# Исходящий обзвон: Retell Batch Call API (ТЗ п.5)
# --------------------------------------------------------------------------- #
def create_batch_call(campaign_name):
    """Вызывается кнопкой «Запустить» в Call Campaign."""
    campaign = frappe.get_doc("Call Campaign", campaign_name)

    # Демо-кампанию запускать нельзя — в ней тестовые номера.
    if campaign.get("campaign_source") == "demo_seed_2026":
        frappe.throw(
            "Это демонстрационная кампания с тестовыми номерами, запускать её нельзя. "
            "Создайте свою кампанию (New), укажите реальный From Number и добавьте своих лидов."
        )

    settings = utils.get_settings()
    if not settings.get("retell_enabled"):
        frappe.throw("Retell не включён в настройках Logtex CRM")

    from_number = campaign.get("from_number") or settings.get("retell_default_from_number")
    if not from_number:
        frappe.throw("Не задан from-номер для обзвона (в кампании или настройках)")

    # from-номер должен быть реальным номером Zadarma/Retell. Тестовый из демо-кампании
    # (+48000000000) отсекаем, чтобы случайно не обзвонить номера из списка.
    digits = "".join(c for c in from_number if c.isdigit())
    if digits in ("48000000000", "") or set(digits) == {"0"} or "0000000" in digits:
        frappe.throw(
            "Похоже, указан тестовый from-номер. Впишите реальный номер "
            "(например +48222662063 или +17272910098) в поле From Number кампании."
        )

    tasks, bad = [], []
    for row in (campaign.leads or []):
        # номера в базе записаны как удобно человеку («+381 69 700818»),
        # а Retell принимает только + и цифры — приводим к нужному виду
        number = _e164(row.phone)
        if not number or len(number) < 8:
            if row.phone:
                bad.append(row.phone)
            continue
        tasks.append({
            "to_number": number,
            "retell_llm_dynamic_variables": _dynamic_vars(row, campaign),
        })
    if not tasks:
        frappe.throw("В кампании нет пригодных номеров для обзвона"
                     + (f". Не распознаны: {', '.join(bad[:5])}" if bad else ""))

    body = {"from_number": _e164(from_number), "name": campaign.name, "tasks": tasks}
    agent_id = _resolve_agent_id(campaign.get("retell_agent_id"))
    if agent_id:
        body["override_agent_id"] = agent_id

    # ВАЖНО: правильный endpoint /create-batch-call (без /v2/), проверено на боевом ключе.
    resp = _retell_api("POST", "/create-batch-call", body)
    batch_id = resp.get("batch_call_id") or resp.get("id")

    campaign.db_set("batch_call_id", batch_id, update_modified=False)
    campaign.db_set("status", "Running", update_modified=False)
    frappe.db.commit()
    return {"batch_call_id": batch_id, "tasks": len(tasks)}


def reconcile_running_campaigns():
    """
    Подстраховка (scheduler): если webhook статуса потерялся — можно дотянуть статус.
    Retell не всегда отдаёт batch-статус синхронно, поэтому здесь только лёгкая ревизия/лог.
    """
    running = frappe.get_all("Call Campaign", filters={"status": "Running"}, pluck="name")
    for name in running:
        # Место для GET-запроса статуса батча, если он понадобится.
        frappe.logger("logtex_crm").debug(f"reconcile campaign {name}")


# --------------------------------------------------------------------------- #
# Retell API helper
# --------------------------------------------------------------------------- #
def _retell_api(method, path, body=None, params=None):
    settings = utils.get_settings()
    api_key = settings.get_password_safe("retell_api_key")
    if not api_key:
        frappe.throw("Не задан Retell API Key")
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    url = RETELL_API_BASE + path
    if method == "POST":
        r = requests.post(url, headers=headers, params=params, json=body or {}, timeout=30)
    else:
        r = requests.get(url, headers=headers, params=params, timeout=30)
    if r.status_code >= 400:
        # Retell пишет причину в теле ответа — без неё в интерфейсе виден
        # только «400 Bad Request», по которому невозможно понять, что не так.
        try:
            detail = json.dumps(r.json(), ensure_ascii=False)
        except Exception:
            detail = (r.text or "")[:400]
        frappe.throw(f"Retell отклонил запрос ({r.status_code}): {detail}",
                     title="Ошибка Retell")
    return r.json()


def _retell_list(method, path, body=None):
    """
    Постраничный обход «версионных» списочных методов Retell (/v2/..., /v3/...).

    Старые методы (GET /list-agents, GET /list-phone-numbers) отдавали просто
    массив; Retell их отключает (см. deprecation notice от 15.06.2026 и 31.07.2026).
    Новые отвечают объектом:

        {"items": [...], "pagination_key": "...", "has_more": true}

    поэтому страницы нужно дочитывать до конца — иначе при большом числе ботов
    или номеров будет виден только первый десяток и поиск бота по имени
    начнёт «терять» агентов.
    """
    items, key, guard = [], None, 0
    while True:
        params = {"limit": RETELL_LIST_PAGE_SIZE}
        if key:
            params["pagination_key"] = key
        page = _retell_api(method, path, body=body, params=params)

        # Подстраховка: если метод вдруг ответит старым форматом (голый массив).
        if isinstance(page, list):
            items.extend(page)
            break

        page = page or {}
        items.extend(page.get("items") or [])
        key = page.get("pagination_key")
        guard += 1
        if not page.get("has_more") or not key or guard >= 50:
            break
    return items


def list_agents(channel="voice"):
    """
    Список ботов: POST /v2/list-agents.

    Замена отключённого GET /list-agents. Фильтр channel отделяет голосовых
    ботов от чатовых: телефония работает только с голосовыми.
    """
    body = {}
    if channel:
        body["filter_criteria"] = {
            "channel": {"type": "string", "op": "eq", "value": channel}
        }
    queued = list(getattr(frappe.local, "message_log", None) or [])
    try:
        return _retell_list("POST", "/v2/list-agents", body=body)
    except Exception:
        if not body:
            raise
        # Если Retell не принял фильтр (сменил его формат), забираем всех ботов и
        # отбираем голосовых у себя: обзвон не должен вставать из-за формы фильтра.
        #
        # Сообщение об ошибке тоже убираем: frappe.throw кладёт красное окно в
        # очередь ДО того, как выбросить исключение, а исключение мы здесь гасим.
        # Иначе оператор увидит «Ошибка Retell» поверх успешно запущенного обзвона,
        # решит, что запуск не прошёл, и нажмёт «Запустить» второй раз — лиды
        # будут обзвонены дважды.
        try:
            frappe.local.message_log = queued
        except Exception:
            pass
        frappe.log_error(frappe.get_traceback(), "logtex_crm: retell list-agents filter")
        rows = _retell_list("POST", "/v2/list-agents", body={})
        return [r for r in rows if (r.get("channel") or channel) == channel]


def list_phone_numbers():
    """Номера аккаунта: GET /v2/list-phone-numbers (замена GET /list-phone-numbers)."""
    return _retell_list("GET", "/v2/list-phone-numbers")


def list_agent_versions(agent_id):
    """
    Версии бота: GET /list-agent-versions/{agent_id}.

    Замена GET /get-agent-versions/{agent_id}, который Retell отключает
    с 15.09.2026.
    """
    return _retell_list("GET", "/list-agent-versions/" + str(agent_id or ""))


def get_agent(agent_id):
    """
    Полная карточка бота: GET /get-agent/{agent_id}.

    Нужен потому, что новый список (/v2/list-agents) отдаёт только имя и код
    бота, без настроек: webhook, полей извлечения и признака публикации там нет.
    """
    return _retell_api("GET", "/get-agent/" + str(agent_id or "")) or {}


def _e164(phone):
    """
    Номер в формате, который принимает Retell: плюс и цифры.

    Учитываем, как номера реально записаны в базе заказчика:
      «+381 69 700818»    -> +38169700818
      «00381 32 373 533»  -> +38132373533   (00 — международный префикс)
      «8 916 123-45-67»   -> +79161234567   (российская восьмёрка)
    """
    if not phone:
        return None
    raw = str(phone).strip()
    digits = "".join(c for c in raw if c.isdigit())
    if not digits:
        return None
    if digits.startswith("00"):
        digits = digits[2:]
    elif not raw.startswith("+") and len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    return "+" + digits if digits else None


def _resolve_agent_id(value):
    """
    В поле агента можно указать и код (agent_...), и просто имя бота.
    Имя приходится переводить в код: Retell принимает только код,
    иначе отвечает 400 и обзвон не стартует.
    """
    value = (value or "").strip()
    if not value or value.startswith("agent_"):
        return value or None
    try:
        for a in (list_agents() or []):
            if (a.get("agent_name") or "").strip().lower() == value.lower():
                return a.get("agent_id")
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: resolve agent id")
    frappe.throw(
        f"Бот «{value}» не найден в Retell. Впишите в поле Retell Agent ID "
        f"точное имя бота или его код (начинается с agent_).")


# --------------------------------------------------------------------------- #
# Вспомогательное
# --------------------------------------------------------------------------- #
def _verify_signature(raw_body):
    """
    Best-effort проверка X-Retell-Signature.
    Пусто в настройках → проверка выключена. На бою рекомендуется Retell.verify() из SDK.
    """
    settings = utils.get_settings()
    secret = settings.get_password_safe("retell_webhook_secret")
    if not secret:
        return True
    received = frappe.get_request_header("X-Retell-Signature") or ""
    expected = hmac.new(secret.encode(), raw_body or b"", hashlib.sha256).hexdigest()
    return hmac.compare_digest(received, expected) or hmac.compare_digest(received, f"v1={expected}")


def _map_interest(value):
    return _INTEREST_MAP.get((value or "").strip().lower())


def _compose_notes(data):
    parts = []
    if data.get("call_purpose_summary"):
        parts.append(data["call_purpose_summary"])
    if data.get("additional_questions"):
        parts.append("Доп. вопросы: " + str(data["additional_questions"]))
    return "\n\n".join(parts)


def _duration(call):
    try:
        ms = call.get("duration_ms")
        if ms:
            return int(int(ms) / 1000)
        start, end = call.get("start_timestamp"), call.get("end_timestamp")
        if start and end:
            return int((int(end) - int(start)) / 1000)
    except Exception:
        pass
    return 0


def _org_of(party):
    """Название организации с карточки — ТОЛЬКО если такая запись реально есть.

    На лиде поле organization хранит текст, а в Quote Request это Link на
    CRM Organization. Если записи нет, insert падал с LinkValidationError и
    запрос на товар терялся — поэтому проверяем существование.
    """
    name = None
    if party.get("organization"):
        # звонили по номеру самой компании — она и есть организация запроса
        name = party["organization"]
    elif party.get("deal"):
        name = frappe.db.get_value("CRM Deal", party["deal"], "organization")
    elif party.get("lead"):
        name = frappe.db.get_value("CRM Lead", party["lead"], "organization")
    if not name and party.get("contact"):
        # звонили сотруднику — компанию берём с его карточки
        name = frappe.db.get_value("Contact", party["contact"], "custom_organization") \
            or frappe.db.get_value("Contact", party["contact"], "company_name")
    if name and frappe.db.exists("CRM Organization", name):
        return name
    return None


def _dynamic_vars(row, campaign):
    dv = {}
    if row.get("lead_name"):
        dv["lead_name"] = row.lead_name
    if row.get("reference_docname"):
        dv["crm_reference"] = row.reference_docname
    if campaign.get("project"):
        dv["project"] = campaign.project
    return dv


def _apply(doc, values):
    meta = frappe.get_meta(doc.doctype)
    for field, value in values.items():
        if value is not None and meta.has_field(field):
            doc.set(field, value)


def _set(doctype, name, values):
    meta = frappe.get_meta(doctype)
    payload = {f: v for f, v in values.items() if v is not None and meta.has_field(f)}
    if payload:
        frappe.db.set_value(doctype, name, payload)
