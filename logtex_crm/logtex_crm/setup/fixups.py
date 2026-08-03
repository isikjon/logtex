# -*- coding: utf-8 -*-
"""
Разовые правки к партии багов от 25.07.2026.

Запуск: bench --site <site> execute logtex_crm.setup.fixups.run
Идемпотентно, можно гонять повторно.
"""

import json

import frappe

_OWN = ("haba", "amwals")


# --------------------------------------------------------------------------- #
# 1. Фантомное поле "project" в раскладках Quick Entry (осталось от старой версии,
#    в meta такого поля нет → форма рисует необязуемое "Project *" и не даёт сохранять)
# --------------------------------------------------------------------------- #
def _is_project(x):
    return x == "project" or (isinstance(x, dict) and x.get("fieldname") == "project")


def _strip(o):
    if isinstance(o, dict):
        out = {}
        for k, v in o.items():
            if k == "fields" and isinstance(v, list):
                v = [_strip(x) for x in v if not _is_project(x)]
            else:
                v = _strip(v)
            out[k] = v
        return out
    if isinstance(o, list):
        return [_strip(x) for x in o]
    return o


def strip_phantom_project():
    touched = []
    for name in frappe.get_all("CRM Fields Layout", pluck="name"):
        raw = frappe.db.get_value("CRM Fields Layout", name, "layout")
        if not raw or '"project"' not in raw:
            continue
        try:
            data = json.loads(raw)
        except Exception:
            continue
        cleaned = _strip(data)
        new_raw = json.dumps(cleaned, ensure_ascii=False)
        if new_raw != raw:
            frappe.db.set_value("CRM Fields Layout", name, "layout", new_raw,
                                update_modified=False)
            touched.append(name)
    print("  strip_phantom_project:", touched or "нечего чистить")
    return touched


# --------------------------------------------------------------------------- #
# 2. Старые значения "Haba"/"Amwals" в bot_suggested_company (проставлены до фикса)
# --------------------------------------------------------------------------- #
def clear_bot_haba():
    cleared = []
    for dt in ("CRM Lead", "CRM Deal", "Contact"):
        meta = frappe.get_meta(dt)
        if not meta.has_field("bot_suggested_company"):
            continue
        rows = frappe.get_all(dt, fields=["name", "bot_suggested_company"],
                              filters={"bot_suggested_company": ["!=", ""]})
        for r in rows:
            val = (r.bot_suggested_company or "").strip().lower()
            if any(o in val for o in _OWN):
                frappe.db.set_value(dt, r.name, "bot_suggested_company", "",
                                    update_modified=False)
                cleared.append(f"{dt}:{r.name}")
    print("  clear_bot_haba:", cleared or "нечего чистить")
    return cleared


# --------------------------------------------------------------------------- #
# 3. Догнать перенос истории на уже сконвертированные сделки (до появления хука)
# --------------------------------------------------------------------------- #
def backfill_convert_carryover():
    from logtex_crm.api.utils import on_deal_after_insert
    done = []
    for name in frappe.get_all("CRM Deal", filters={"lead": ["!=", ""]}, pluck="name"):
        doc = frappe.get_doc("CRM Deal", name)
        if not doc.get("lead"):
            continue
        on_deal_after_insert(doc)
        done.append(name)
    print("  backfill_convert_carryover: сделок обработано", len(done))
    return done


# --------------------------------------------------------------------------- #
# 4. Переименовать уже существующие заметки о звонках — добавить контакт/компанию/номер,
#    чтобы «Звонок Retell 09:53» не были неотличимы.
# --------------------------------------------------------------------------- #
def _card_number(dt, name):
    try:
        if dt in ("CRM Lead",):
            return frappe.db.get_value(dt, name, "mobile_no") or \
                frappe.db.get_value(dt, name, "phone")
        if dt == "Contact":
            return frappe.db.get_value(dt, name, "mobile_no")
    except Exception:
        pass
    return None


def relabel_existing_notes():
    from logtex_crm.api.retell import _card_label
    renamed = []
    notes = frappe.get_all(
        "FCRM Note",
        filters={"title": ["like", "Звонок%"]},
        fields=["name", "reference_doctype", "reference_docname", "creation"],
    )
    for n in notes:
        if not n.reference_doctype or not n.reference_docname:
            continue
        person, company = _card_label(n.reference_doctype, n.reference_docname)
        number = _card_number(n.reference_doctype, n.reference_docname)
        who = " · ".join(x for x in [person, company] if x)
        when = frappe.utils.get_datetime(n.creation).strftime("%d.%m.%Y %H:%M")
        bits = [b for b in [number, who] if b]
        new_title = "Звонок · " + " · ".join(bits) + " · " + when if bits \
            else "Звонок · " + when
        if new_title != frappe.db.get_value("FCRM Note", n.name, "title"):
            frappe.db.set_value("FCRM Note", n.name, "title", new_title,
                                update_modified=False)
            renamed.append(n.name)
    print("  relabel_existing_notes: переименовано", len(renamed))
    return renamed


# --------------------------------------------------------------------------- #
# 5. Поля-телефоны из типа Phone → Data. Тип Phone требует код страны и роняет
#    импорт («Country Code Required»). Для CRM с международными номерами Data проще.
# --------------------------------------------------------------------------- #
def phone_fields_to_data():
    # Frappe запрещает менять Phone→Data через ORM (валидатор), но в БД это тот же
    # varchar — меняем напрямую db.set_value, схему трогать не нужно.
    changed = []
    for cf in frappe.get_all("Custom Field", filters={"fieldtype": "Phone"},
                             fields=["name", "dt", "fieldname"]):
        frappe.db.set_value("Custom Field", cf.name,
                            {"fieldtype": "Data", "options": ""}, update_modified=False)
        changed.append(f"{cf.dt}.{cf.fieldname}")
    frappe.clear_cache()
    print("  phone_fields_to_data:", changed or "нечего менять")
    return changed


# --------------------------------------------------------------------------- #
# 6. Дозаполнить медиа звонков: (а) recording_url_path для активной кнопки плеера,
#    (б) Заметку Summary+Транскрипт, привязанную к самому звонку (видно в окне звонка).
# --------------------------------------------------------------------------- #
def ensure_recording_path_field():
    """Плеер во фронте CRM берёт звук из recording_url_path, а этого поля в текущей
    версии доктайпа нет (есть только recording_url) — поэтому кнопка неактивна.
    Заводим поле, чтобы плеер получил ссылку."""
    if frappe.db.exists("Custom Field",
                        {"dt": "CRM Call Log", "fieldname": "recording_url_path"}):
        print("  recording_url_path: уже есть")
        return
    cf = frappe.new_doc("Custom Field")
    cf.dt = "CRM Call Log"
    cf.fieldname = "recording_url_path"
    cf.label = "Recording URL Path"
    cf.fieldtype = "Small Text"
    cf.insert_after = "recording_url"
    cf.hidden = 1
    cf.flags.ignore_permissions = True
    cf.insert(ignore_permissions=True)
    frappe.clear_cache()
    print("  recording_url_path: создано")


def backfill_call_media():
    from logtex_crm.api.retell import _add_call_note
    ensure_recording_path_field()
    logs = frappe.get_all(
        "CRM Call Log",
        filters={"telephony_medium": ["in", ["Retell", "Zadarma"]]},
        fields=["name", "recording_url", "recording_url_path", "transcript", "note",
                "reference_doctype", "reference_docname", "type"],
    )
    log_meta = frappe.get_meta("CRM Call Log")
    rec_fixed, note_fixed = 0, 0
    for l in logs:
        upd = {}
        if l.recording_url and not l.recording_url_path \
                and log_meta.has_field("recording_url_path"):
            upd["recording_url_path"] = l.recording_url
            rec_fixed += 1
        if not l.note and l.transcript:
            summary = ""
            if l.reference_doctype and l.reference_docname \
                    and frappe.get_meta(l.reference_doctype).has_field("bot_call_summary"):
                summary = frappe.db.get_value(l.reference_doctype, l.reference_docname,
                                              "bot_call_summary") or ""
            external = frappe.db.get_value("CRM Call Log", l.name,
                                           "from" if l.type == "Incoming" else "to")
            direction = "inbound" if l.type == "Incoming" else "outbound"
            note_name = _add_call_note(l.reference_doctype, l.reference_docname, l.name,
                                       summary, l.transcript, external=external,
                                       direction=direction)
            if note_name:
                upd["note"] = note_name
                note_fixed += 1
        if upd:
            frappe.db.set_value("CRM Call Log", l.name, upd, update_modified=False)
    print(f"  backfill_call_media: recording_url_path={rec_fixed}, notes={note_fixed}")


# --------------------------------------------------------------------------- #
# 7. Quote Request: поле project — устаревший Select со старыми значениями.
#    Приводим к тому же справочнику, что и везде (Nexosz Project), плюс подписи RU.
# --------------------------------------------------------------------------- #
def fix_quote_request_project():
    if not frappe.db.exists("DocType", "Quote Request"):
        print("  Quote Request: доктайпа нет")
        return
    meta = frappe.get_meta("Quote Request")
    df = meta.get_field("project")
    if not df:
        print("  Quote Request: поля project нет")
        return
    if df.fieldtype == "Link" and df.options == "Nexosz Project":
        print("  Quote Request.project: уже Link на Nexosz Project")
        return
    # у стандартного (не Custom) поля тип меняем через Property Setter
    for prop, value, ptype in [("fieldtype", "Link", "Select"),
                               ("options", "Nexosz Project", "Text"),
                               ("label", "Nexosz Project", "Data")]:
        ps_name = f"Quote Request-project-{prop}"
        if frappe.db.exists("Property Setter", ps_name):
            frappe.db.set_value("Property Setter", ps_name, "value", value,
                                update_modified=False)
        else:
            frappe.get_doc({
                "doctype": "Property Setter", "doctype_or_field": "DocField",
                "doc_type": "Quote Request", "field_name": "project",
                "property": prop, "value": value, "property_type": ptype,
            }).insert(ignore_permissions=True)
    # старые значения (Amwals/Alpha/NG/LUX) чистим, если такого проекта нет в справочнике
    valid = set(frappe.get_all("Nexosz Project", pluck="name"))
    for r in frappe.get_all("Quote Request", fields=["name", "project"]):
        if r.project and r.project not in valid:
            frappe.db.set_value("Quote Request", r.name, "project", None,
                                update_modified=False)
    frappe.clear_cache()
    print("  Quote Request.project -> Link на Nexosz Project")


# --------------------------------------------------------------------------- #
# 8. Права: Sales User должен видеть кампании обзвона (иначе менеджер не запустит обзвон)
# --------------------------------------------------------------------------- #
def grant_campaign_perms():
    from frappe.permissions import add_permission, update_permission_property
    granted = []
    for dt in ["Call Campaign", "Quote Request"]:
        if not frappe.db.exists("DocType", dt):
            continue
        for role in ["Sales User", "Sales Manager"]:
            has = frappe.db.exists("Custom DocPerm", {"parent": dt, "role": role}) \
                or frappe.db.exists("DocPerm", {"parent": dt, "role": role})
            if not has:
                add_permission(dt, role, 0)
                granted.append(f"{dt}/{role}")
            for prop in ["read", "write", "create"]:
                update_permission_property(dt, role, 0, prop, 1)
    frappe.clear_cache()
    print("  grant_campaign_perms:", granted or "права уже были, обновлены")


# --------------------------------------------------------------------------- #
# 9. Косметика: у служебных Column Break нет label — Frappe пишет предупреждения
# --------------------------------------------------------------------------- #
def label_column_breaks():
    fixed = []
    for cf in frappe.get_all("Custom Field",
                             filters={"fieldtype": ["in", ["Column Break", "Section Break"]]},
                             fields=["name", "dt", "fieldname", "label"]):
        if cf.label:
            continue
        frappe.db.set_value("Custom Field", cf.name, "label", " ", update_modified=False)
        fixed.append(f"{cf.dt}.{cf.fieldname}")
    frappe.clear_cache()
    print(f"  label_column_breaks: подписано {len(fixed)}")


# --------------------------------------------------------------------------- #
# 10. Секреты: zadarma_api_key хранился как Data (открытым текстом в БД).
#     Переводим в Password — значение шифруется, в списках не светится.
# --------------------------------------------------------------------------- #
def encrypt_api_keys():
    dt = "Logtex CRM Settings"
    changed = []
    for fname in ["zadarma_api_key"]:
        df = frappe.get_meta(dt).get_field(fname)
        if not df or df.fieldtype == "Password":
            continue
        current = frappe.db.get_single_value(dt, fname)
        cf = frappe.db.get_value("Custom Field", {"dt": dt, "fieldname": fname}, "name")
        if cf:
            frappe.db.set_value("Custom Field", cf, "fieldtype", "Password",
                                update_modified=False)
        else:
            ps = f"{dt}-{fname}-fieldtype"
            if frappe.db.exists("Property Setter", ps):
                frappe.db.set_value("Property Setter", ps, "value", "Password",
                                    update_modified=False)
            else:
                frappe.get_doc({
                    "doctype": "Property Setter", "doctype_or_field": "DocField",
                    "doc_type": dt, "field_name": fname, "property": "fieldtype",
                    "value": "Password", "property_type": "Select",
                }).insert(ignore_permissions=True)
        frappe.clear_cache()
        # перезаписываем значение, чтобы оно легло в зашифрованное хранилище
        if current:
            doc = frappe.get_single(dt)
            doc.set(fname, current)
            doc.flags.ignore_mandatory = True
            doc.save(ignore_permissions=True)
        changed.append(fname)
    print("  encrypt_api_keys:", changed or "уже зашифрованы")


def set_webhook_secrets():
    """Вебхуки Retell/Zadarma открыты наружу (иначе телефония не достучится).
    Без секрета кто угодно, зная URL, может прислать фейковый звонок.
    Генерируем секреты — их надо прописать в кабинетах Retell/Zadarma."""
    import secrets as pysecrets
    doc = frappe.get_single("Logtex CRM Settings")
    out = {}
    for fname in ["retell_webhook_secret", "zadarma_webhook_secret"]:
        if not doc.meta.get_field(fname):
            continue
        if doc.get_password(fname, raise_exception=False):
            out[fname] = "(уже задан)"
            continue
        val = pysecrets.token_urlsafe(24)
        doc.set(fname, val)
        out[fname] = val
    doc.flags.ignore_mandatory = True
    doc.save(ignore_permissions=True)
    frappe.db.commit()
    print("  секреты вебхуков:")
    for k, v in out.items():
        print(f"    {k} = {v}")
    print("    ^ прописать в кабинете Retell/Zadarma в настройках вебхука")
    return out


# --------------------------------------------------------------------------- #
# 11. Индексы на «горячих» полях: при каждом входящем звонке ищем карточку по
#     номеру телефона. Без индекса это full scan — на тысячах записей заметно.
# --------------------------------------------------------------------------- #
def add_hot_indexes():
    targets = [
        ("CRM Lead", "mobile_no"),
        ("CRM Lead", "phone"),
        ("CRM Deal", "mobile_no"),
        ("CRM Call Log", "retell_call_id"),
        ("Contact", "mobile_no"),
    ]
    done, skipped = [], []
    for dt, field in targets:
        if not frappe.db.exists("DocType", dt) or not frappe.get_meta(dt).has_field(field):
            continue
        table = f"tab{dt}"
        try:
            existing = frappe.db.sql(
                f"SHOW INDEX FROM `{table}` WHERE Column_name=%s", field)
            if existing:
                skipped.append(f"{dt}.{field}")
                continue
            frappe.db.sql(f"ALTER TABLE `{table}` ADD INDEX `idx_{field}` (`{field}`)")
            done.append(f"{dt}.{field}")
        except Exception as e:
            skipped.append(f"{dt}.{field} ({str(e)[:40]})")
    frappe.db.commit()
    print(f"  add_hot_indexes: создано {done or '—'}; пропущено {skipped or '—'}")


# --------------------------------------------------------------------------- #
# 12. Висячие привязки звонков к уже удалённым карточкам
# --------------------------------------------------------------------------- #
def clean_orphan_links():
    removed = 0
    for dl in frappe.get_all("Dynamic Link",
                             filters={"parenttype": "CRM Call Log"},
                             fields=["name", "link_doctype", "link_name"]):
        if dl.link_name and dl.link_doctype \
                and not frappe.db.exists(dl.link_doctype, dl.link_name):
            frappe.db.delete("Dynamic Link", {"name": dl.name})
            removed += 1
    # заметки на удалённые карточки
    for n in frappe.get_all("FCRM Note",
                            filters={"reference_doctype": ["is", "set"]},
                            fields=["name", "reference_doctype", "reference_docname"]):
        if n.reference_docname and not frappe.db.exists(n.reference_doctype,
                                                        n.reference_docname):
            frappe.db.delete("FCRM Note", {"name": n.name})
            removed += 1
    frappe.db.commit()
    print(f"  clean_orphan_links: удалено висячих {removed}")


def run():
    print("=== fixups 25.07 ===")
    fix_quote_request_project()
    grant_campaign_perms()
    label_column_breaks()
    encrypt_api_keys()
    add_hot_indexes()
    clean_orphan_links()
    clean_system_contacts()
    strip_phantom_project()
    clear_bot_haba()
    backfill_convert_carryover()
    relabel_existing_notes()
    phone_fields_to_data()
    backfill_call_media()
    frappe.db.commit()
    frappe.clear_cache()
    print("=== done ===")


# --------------------------------------------------------------------------- #
# 13. Удалить служебные контакты (postmaster@, mailer-daemon@ и т.п.),
#     которые Frappe автоматически завёл при разборе входящей почты.
# --------------------------------------------------------------------------- #
def clean_system_contacts():
    from logtex_crm.api.dedupe import is_system_address
    removed = []
    for c in frappe.get_all("Contact", fields=["name"]):
        emails = frappe.get_all("Contact Email", filters={"parent": c.name},
                                pluck="email_id")
        if not emails:
            continue
        if all(is_system_address(e) for e in emails):
            try:
                frappe.delete_doc("Contact", c.name, force=True,
                                  ignore_permissions=True, delete_permanently=True)
                removed.append(c.name)
            except Exception:
                pass
    frappe.db.commit()
    print(f"  clean_system_contacts: удалено {len(removed)} — {removed[:8]}")
    return removed


# --------------------------------------------------------------------------- #
# 14. Перепометить уже существующие карточки как возможные дубли
# --------------------------------------------------------------------------- #
def flag_existing_duplicates():
    from logtex_crm.api.dedupe import validate_duplicates
    flagged = []
    for dt in ("CRM Organization", "CRM Lead", "Contact"):
        if not frappe.get_meta(dt).has_field("is_possible_duplicate"):
            continue
        for name in frappe.get_all(dt, pluck="name"):
            doc = frappe.get_doc(dt, name)
            before = doc.get("is_possible_duplicate")
            try:
                validate_duplicates(doc)
            except Exception:
                continue
            if doc.get("is_possible_duplicate") != before:
                frappe.db.set_value(dt, name, {
                    "is_possible_duplicate": doc.get("is_possible_duplicate") or 0,
                    "duplicate_of": doc.get("duplicate_of"),
                    "duplicate_reason": doc.get("duplicate_reason"),
                }, update_modified=False)
                if doc.get("is_possible_duplicate"):
                    flagged.append(f"{dt}:{name}")
    frappe.db.commit()
    print(f"  flag_existing_duplicates: помечено {len(flagged)}")
    for f in flagged[:15]:
        print(f"    {f}")
    return flagged


# --------------------------------------------------------------------------- #
# 15. Скачать записи разговоров к себе (иначе плеер в карточке не запускается)
# --------------------------------------------------------------------------- #
def backfill_local_recordings(limit=100):
    from logtex_crm.api.retell import store_recording
    rows = frappe.get_all(
        "CRM Call Log",
        filters={"recording_url": ["not in", ["", None]]},
        fields=["name", "recording_url", "recording_url_path"], limit=limit,
    )
    ok = 0
    for r in rows:
        if r.recording_url_path and str(r.recording_url_path).startswith("/"):
            continue  # уже локальная
        if store_recording(r.name, r.recording_url):
            ok += 1
    frappe.db.commit()
    print(f"  backfill_local_recordings: сохранено локально {ok} из {len(rows)}")
    return ok


# --------------------------------------------------------------------------- #
# 16. Дозаполнить у запросов проект и ответственного (раньше оставались пустыми)
# --------------------------------------------------------------------------- #
def backfill_quote_requests():
    fixed = []
    for qr in frappe.get_all("Quote Request",
                             fields=["name", "organization", "contact", "project",
                                     "responsible_manager", "source_call"]):
        payload = {}
        org = qr.organization
        # если организация не проставлена — вытащим её из звонка/контакта
        if not org and qr.source_call and frappe.db.exists("CRM Call Log", qr.source_call):
            ref_dt, ref_dn = frappe.db.get_value(
                "CRM Call Log", qr.source_call,
                ["reference_doctype", "reference_docname"])
            if ref_dt and ref_dn and frappe.db.exists(ref_dt, ref_dn):
                meta = frappe.get_meta(ref_dt)
                if ref_dt == "CRM Organization":
                    org = ref_dn
                elif meta.has_field("organization"):
                    org = frappe.db.get_value(ref_dt, ref_dn, "organization")
                if org and frappe.db.exists("CRM Organization", org):
                    payload["organization"] = org
                else:
                    org = None
        if not qr.contact and org:
            c = frappe.get_all("Contact", filters={"custom_organization": org},
                               pluck="name", limit=1)
            if c:
                payload["contact"] = c[0]
        if org and frappe.db.exists("CRM Organization", org):
            if not qr.project:
                p = frappe.db.get_value("CRM Organization", org, "custom_nexosz_project")
                if p:
                    payload["project"] = p
            if not qr.responsible_manager:
                m = frappe.db.get_value("CRM Organization", org, "responsible_manager")
                if m:
                    payload["responsible_manager"] = m
        if payload:
            frappe.db.set_value("Quote Request", qr.name, payload, update_modified=False)
            fixed.append(f"{qr.name}: {payload}")
    frappe.db.commit()
    print(f"  backfill_quote_requests: дозаполнено {len(fixed)}")
    for f in fixed:
        print(f"    {f}")
    return fixed


# --------------------------------------------------------------------------- #
# 17. Переназначить записи, созданные телефонией под гостем
# --------------------------------------------------------------------------- #
def reassign_guest_records():
    """Всё, что бот создал с владельцем Guest, отдать ответственному из настроек."""
    from logtex_crm.api.utils import default_manager
    mgr = default_manager()
    if not mgr:
        print("  не задан «Ответственный по умолчанию» в Logtex CRM Settings — пропускаю")
        return []
    changed = []
    targets = [
        ("CRM Lead", ["lead_owner", "responsible_manager"]),
        ("CRM Deal", ["deal_owner", "responsible_manager"]),
        ("Quote Request", ["responsible_manager"]),
        ("CRM Organization", ["responsible_manager"]),
        ("Contact", ["responsible_manager"]),
    ]
    for dt, fields in targets:
        if not frappe.db.exists("DocType", dt):
            continue
        meta = frappe.get_meta(dt)
        for row in frappe.get_all(dt, fields=["name", "owner"], limit_page_length=0):
            payload = {}
            if row.owner == "Guest":
                payload["owner"] = mgr
            for f in fields:
                if not meta.has_field(f):
                    continue
                cur = frappe.db.get_value(dt, row.name, f)
                if cur in (None, "", "Guest"):
                    payload[f] = mgr
            if payload:
                frappe.db.set_value(dt, row.name, payload, update_modified=False)
                changed.append(f"{dt}:{row.name}")
    frappe.db.commit()
    print(f"  reassign_guest_records: переназначено {len(changed)} на {mgr}")
    return changed


# --------------------------------------------------------------------------- #
# 18. Дозаполнить в запросах, кто именно звонил (по данным из Retell)
# --------------------------------------------------------------------------- #
def backfill_quote_callers():
    from logtex_crm.api.retell import _retell_api
    fixed = []
    for qr in frappe.get_all("Quote Request",
                             filters={"source_retell_call_id": ["not in", ["", None]]},
                             fields=["name", "source_retell_call_id", "caller_name"]):
        if qr.caller_name:
            continue
        try:
            c = _retell_api("GET", "/v2/get-call/" + qr.source_retell_call_id)
        except Exception:
            continue
        d = ((c.get("call_analysis") or {}).get("custom_analysis_data") or {})
        payload = {
            "caller_name": d.get("caller_name"),
            "caller_email": d.get("contact_email"),
            "caller_phone": d.get("contact_phone_or_mobile"),
            "caller_whatsapp": d.get("contact_whatsapp"),
        }
        payload = {k: v for k, v in payload.items() if v}
        if payload:
            frappe.db.set_value("Quote Request", qr.name, payload, update_modified=False)
            fixed.append(f"{qr.name}: {payload.get('caller_name')}")
    frappe.db.commit()
    print(f"  backfill_quote_callers: дозаполнено {len(fixed)}")
    for f in fixed:
        print(f"    {f}")
    return fixed


# --------------------------------------------------------------------------- #
# 19. Восстановить историю предложений бота из уже записанных звонков
# --------------------------------------------------------------------------- #
def backfill_bot_suggestions():
    """
    Раньше каждый новый звонок затирал поля Bot Data предыдущего. Сами звонки
    при этом сохранились, поэтому историю можно собрать заново из них.
    """
    from logtex_crm.api.retell import _retell_api
    filled = []
    logs = frappe.get_all(
        "CRM Call Log",
        filters={"telephony_medium": "Retell", "retell_call_id": ["not in", ["", None]]},
        fields=["name", "retell_call_id", "reference_doctype", "reference_docname",
                "creation"],
        order_by="creation asc",
    )
    for l in logs:
        dt, dn = l.reference_doctype, l.reference_docname
        if not dt or not dn or not frappe.db.exists(dt, dn):
            continue
        if not frappe.get_meta(dt).has_field("bot_suggestions"):
            continue
        # на одну карточку приходится несколько звонков: после каждого сохранения
        # документ в кэше устаревает, поэтому берём свежий
        frappe.clear_document_cache(dt, dn)
        doc = frappe.get_doc(dt, dn)
        if any(r.get("source_call") == l.name for r in (doc.get("bot_suggestions") or [])):
            continue
        try:
            c = _retell_api("GET", "/v2/get-call/" + l.retell_call_id)
        except Exception:
            continue
        ca = c.get("call_analysis") or {}
        d = ca.get("custom_analysis_data") or {}
        from logtex_crm.api.retell import _is_agent_name
        caller = d.get("caller_name")
        email = d.get("contact_email")
        phone = d.get("contact_whatsapp") or d.get("contact_phone_or_mobile")
        if _is_agent_name(caller) and not (email or phone):
            caller = None      # бот записал собственное имя
        if not any([caller, email, phone]):
            continue           # опознать собеседника нечем
        own = ("haba", "amwals")
        comp = d.get("company_name") or ""
        if any(o in comp.lower() for o in own):
            comp = None
        doc.append("bot_suggestions", {
            "call_datetime": l.creation,
            "caller_name": caller,
            "caller_company": comp,
            "caller_email": email,
            "caller_mobile": phone,
            "call_summary": ca.get("call_summary"),
            "review_status": "Не проверено",
            "source_call": l.name,
        })
        doc.flags.ignore_mandatory = True
        doc.save(ignore_permissions=True)
        frappe.db.commit()
        filled.append(f"{dt}:{dn} <- {caller or email or phone}")
    frappe.db.commit()
    print(f"  backfill_bot_suggestions: восстановлено строк {len(filled)}")
    for f in filled:
        print(f"    {f}")
    return filled


def clean_bot_suggestion_noise():
    """Убрать из истории пустые строки и строки с именем самого бота."""
    from logtex_crm.api.retell import _is_agent_name
    removed = 0
    for row in frappe.get_all("Bot Suggestion",
                              fields=["name", "caller_name", "caller_email",
                                      "caller_mobile"]):
        caller = row.caller_name
        if _is_agent_name(caller) and not (row.caller_email or row.caller_mobile):
            caller = None
        if not any([caller, row.caller_email, row.caller_mobile]):
            frappe.db.delete("Bot Suggestion", {"name": row.name})
            removed += 1
        elif caller != row.caller_name:
            frappe.db.set_value("Bot Suggestion", row.name, "caller_name", None,
                                update_modified=False)
    frappe.db.commit()
    print(f"  clean_bot_suggestion_noise: удалено пустых строк {removed}")
    return removed


# --------------------------------------------------------------------------- #
# 20. Summary и расшифровка — крупным блоком вместо узкой строки
# --------------------------------------------------------------------------- #
def enlarge_summary_fields():
    """
    Long Text в боковой панели CRM рисуется маленьким полем в одну-две строки,
    читать длинное резюме в нём невозможно. Text Editor рисуется полноценным
    блоком с прокруткой — переключаем тип, данные при этом не трогаются.
    """
    changed = []
    for fieldname in ("bot_call_summary", "bot_call_transcript"):
        for cf in frappe.get_all("Custom Field", filters={"fieldname": fieldname},
                                 fields=["name", "dt", "fieldtype"]):
            if cf.fieldtype == "Text Editor":
                continue
            frappe.db.set_value("Custom Field", cf.name, "fieldtype", "Text Editor",
                                update_modified=False)
            changed.append(f"{cf.dt}.{fieldname}")
    frappe.db.commit()
    frappe.clear_cache()
    print(f"  enlarge_summary_fields: переключено {len(changed)}")
    return changed


def enable_auto_deal(on=1):
    """Включить автосоздание сделки из запроса на товар."""
    frappe.db.set_value("Logtex CRM Settings", "Logtex CRM Settings",
                        "auto_deal_on_quote_request", 1 if on else 0,
                        update_modified=False)
    frappe.db.commit()
    frappe.clear_cache()
    state = "ВКЛЮЧЕНО" if on else "выключено"
    print(f"  автосоздание сделки из запроса: {state}")


# --------------------------------------------------------------------------- #
# 21. Дозаполнить у запросов телефон и лид — из звонка, по которому они созданы
# --------------------------------------------------------------------------- #
def backfill_quote_identity():
    """
    У запросов от холодного обзвона не было ни компании, ни контакта, ни телефона —
    опознать их в списке было невозможно. Телефон и лид известны из самого звонка,
    берём оттуда.
    """
    fixed = []
    meta = frappe.get_meta("Quote Request")
    for qr in frappe.get_all("Quote Request",
                             fields=["name", "source_call", "caller_phone", "lead",
                                     "organization", "contact", "caller_name"]):
        if not qr.source_call or not frappe.db.exists("CRM Call Log", qr.source_call):
            continue
        cl = frappe.db.get_value("CRM Call Log", qr.source_call,
                                 ["from", "to", "type", "reference_doctype",
                                  "reference_docname"], as_dict=True)
        if not cl:
            continue
        payload = {}
        external = cl.get("from") if cl.get("type") == "Incoming" else cl.get("to")
        if not qr.caller_phone and external and meta.has_field("caller_phone"):
            payload["caller_phone"] = external
        if not qr.lead and cl.reference_doctype == "CRM Lead" \
                and meta.has_field("lead") and frappe.db.exists("CRM Lead",
                                                                cl.reference_docname):
            payload["lead"] = cl.reference_docname
        # имя из карточки лида, если бот не назвал
        if not qr.caller_name and payload.get("lead"):
            nm = frappe.db.get_value("CRM Lead", payload["lead"], "lead_name")
            if nm and not str(nm).startswith(("Lead ", "Retell ", "Zadarma ")):
                payload["caller_name"] = nm
        if payload:
            frappe.db.set_value("Quote Request", qr.name, payload, update_modified=False)
            fixed.append(f"{qr.name}: {payload}")
    frappe.db.commit()
    print(f"  backfill_quote_identity: дозаполнено {len(fixed)}")
    for f in fixed:
        print(f"    {f}")
    return fixed


# --------------------------------------------------------------------------- #
# 22. Страна у контактов: Frappe подставляет системную страну по умолчанию
#     (Poland) в любое поле country — у сербских контактов оказывалась Польша.
# --------------------------------------------------------------------------- #
def fix_contact_country():
    default_country = frappe.db.get_single_value("System Settings", "country")
    fixed, cleared = [], 0
    for c in frappe.get_all("Contact",
                            fields=["name", "country", "custom_organization",
                                    "company_name"]):
        company = c.custom_organization or c.company_name
        org_country = None
        if company and frappe.db.exists("CRM Organization", company):
            org_country = frappe.db.get_value("CRM Organization", company, "country")
        if org_country and c.country != org_country:
            frappe.db.set_value("Contact", c.name, "country", org_country,
                                update_modified=False)
            fixed.append(f"{c.name}: {c.country} -> {org_country}")
        elif not company and c.country == default_country:
            # компании нет, страна проставлена автоматом — достовернее оставить пусто
            frappe.db.set_value("Contact", c.name, "country", None,
                                update_modified=False)
            cleared += 1
    frappe.db.commit()
    print(f"  fix_contact_country: исправлено по компании {len(fixed)}, "
          f"очищено автоподстановок {cleared}")
    for f in fixed[:10]:
        print(f"    {f}")
    return fixed


# --------------------------------------------------------------------------- #
# 23. Поднять телефоны и почту контактов из дочерних таблиц в карточку
# --------------------------------------------------------------------------- #
def sync_contact_primary_channels():
    """
    У контакта номер живёт в Contact Phone, а на карточке показывается поле
    mobile_no. Если у строк не проставлен признак «основной», поле остаётся
    пустым — контакт не виден по номеру и не попадает в обзвон.
    """
    fixed = 0
    for c in frappe.get_all("Contact", fields=["name", "mobile_no", "phone", "email_id"]):
        payload = {}
        if not c.mobile_no or not c.phone:
            rows = frappe.get_all("Contact Phone", filters={"parent": c.name},
                                  fields=["name", "phone", "is_primary_mobile_no",
                                          "is_primary_phone"], order_by="idx asc")
            if rows:
                mob = next((r for r in rows if r.is_primary_mobile_no), None) or rows[0]
                tel = next((r for r in rows if r.is_primary_phone), None) or rows[0]
                if not c.mobile_no and mob.phone:
                    payload["mobile_no"] = mob.phone
                    frappe.db.set_value("Contact Phone", mob.name,
                                        "is_primary_mobile_no", 1, update_modified=False)
                if not c.phone and tel.phone:
                    payload["phone"] = tel.phone
                    frappe.db.set_value("Contact Phone", tel.name,
                                        "is_primary_phone", 1, update_modified=False)
        if not c.email_id:
            em = frappe.get_all("Contact Email", filters={"parent": c.name},
                                fields=["name", "email_id"], order_by="idx asc", limit=1)
            if em:
                payload["email_id"] = em[0].email_id
                frappe.db.set_value("Contact Email", em[0].name, "is_primary", 1,
                                    update_modified=False)
        if payload:
            frappe.db.set_value("Contact", c.name, payload, update_modified=False)
            fixed += 1
    frappe.db.commit()
    print(f"  sync_contact_primary_channels: заполнено карточек {fixed}")
    return fixed
