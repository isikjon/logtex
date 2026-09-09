# -*- coding: utf-8 -*-
"""
Проверка на дубли: название организации, сайт, телефон, email.

Режим МЯГКИЙ: при совпадении показываем предупреждение с указанием существующей
записи, но сохранить разрешаем. Так задумано: один телефон реально может быть
и у компании, и у её сотрудника, жёсткий запрет мешал бы работе.

Переключается флагом `dedupe_strict` в Logtex CRM Settings:
  0 (по умолчанию) — предупреждение
  1                — запрет сохранения

Сравнение НЕ буквальное:
  * телефоны — по последним цифрам (+7 916..., 8916..., +7(916)... = один номер);
  * сайты    — без http/https, www и завершающего слэша, без регистра
               (https://dawtonafrozen.pl/ = www.dawtonafrozen.pl);
  * email    — без регистра.

Подключается через doc_events.validate в hooks.py.
"""

import frappe
from frappe import _

from logtex_crm.api.utils import phone_tail

# Где что проверяем: doctype -> [(fieldname, метка, тип)]
# Типы: text | email | phone | website
CHECKS = {
    "CRM Organization": [
        ("organization_name", "Название организации", "text"),
        ("website", "Сайт", "website"),
        ("custom_email", "Email", "email"),
        ("custom_phone", "Телефон", "phone"),
        ("mobile_phone", "Mobile Phone", "phone"),
        ("whatsapp_no", "Whatsapp", "phone"),
    ],
    "CRM Lead": [
        ("organization", "Название организации", "text"),
        ("website", "Сайт", "website"),
        ("email", "Email", "email"),
        ("mobile_no", "Телефон", "phone"),
        ("phone", "Телефон", "phone"),
        ("mobile_phone", "Mobile Phone", "phone"),
        ("whatsapp_no", "Whatsapp", "phone"),
    ],
    "Contact": [
        ("email_id", "Email", "email"),
        ("mobile_no", "Мобильный", "phone"),
        ("phone", "Телефон", "phone"),
        ("mobile_phone", "Mobile Phone", "phone"),
        ("whatsapp_no", "Whatsapp", "phone"),
    ],
}


def validate_duplicates(doc, method=None):
    """doc_events hook: предупреждаем о дублях."""
    checks = CHECKS.get(doc.doctype)
    if not checks:
        return

    messages, seen_values = [], set()
    plain_messages, first_match = [], None

    for fieldname, label, kind in checks:
        if not doc.meta.has_field(fieldname):
            continue
        raw = (doc.get(fieldname) or "")
        if not isinstance(raw, str):
            raw = str(raw)
        value = raw.strip()
        if not value:
            continue

        # не проверяем одно и то же значение дважды (телефон в двух полях)
        norm = _normalize(value, kind)
        if not norm or norm in seen_values:
            continue
        seen_values.add(norm)

        match = _find_duplicate(doc, fieldname, value, kind)
        if match:
            messages.append(
                _("{0} «{1}» уже используется в записи {2}").format(label, value, match)
            )
            plain_messages.append(f"{label}: {value} → {match}")
            if not first_match:
                first_match = match

    if not messages:
        # дублей нет — снимаем прежнюю пометку, если была
        if doc.meta.has_field("is_possible_duplicate") and doc.get("is_possible_duplicate"):
            doc.is_possible_duplicate = 0
            doc.duplicate_of = None
            doc.duplicate_reason = None
        return

    text = "<br>".join(messages)

    # Помечаем карточку как возможный дубль — она видна по фильтру и в отчёте,
    # а менеджер потом объединит её с основной.
    if doc.meta.has_field("is_possible_duplicate"):
        doc.is_possible_duplicate = 1
        doc.duplicate_of = first_match or None
        doc.duplicate_reason = "; ".join(plain_messages)[:500]

    # Импорт НИКОГДА не должен падать из-за повтора: заказчик грузит большие базы
    # и не может знать заранее, что в них повторяется. Строка загружается,
    # карточка помечается, дубли разбираются потом.
    in_import = bool(getattr(frappe.flags, "in_import", False)
                     or getattr(frappe.flags, "in_import_legacy", False))
    if _strict_mode() and not in_import:
        frappe.throw(text, title=_("Найден дубль"))
    else:
        frappe.msgprint(text, title=_("Возможный дубль"), indicator="orange")


def _strict_mode():
    try:
        return bool(frappe.get_cached_doc("Logtex CRM Settings").get("dedupe_strict"))
    except Exception:
        return False


def _normalize(value, kind):
    value = (value or "").strip()
    if kind == "phone":
        return phone_tail(value)
    if kind == "email":
        return value.lower()
    if kind == "website":
        v = value.lower()
        for prefix in ("https://", "http://"):
            if v.startswith(prefix):
                v = v[len(prefix):]
        if v.startswith("www."):
            v = v[4:]
        return v.rstrip("/")
    return value


def _find_duplicate(doc, fieldname, value, kind):
    """Вернуть name первой другой записи с совпадающим значением."""
    try:
        norm = _normalize(value, kind)
        if not norm:
            return None

        if kind == "phone":
            if len(norm) < 7:
                return None
            return _first_match(doc, {fieldname: ["like", f"%{norm}"]})

        if kind == "website":
            # ищем по «ядру» домена, формат записи значения не важен
            return _first_match(doc, {fieldname: ["like", f"%{norm}%"]})

        if kind == "email":
            return _first_match(doc, {fieldname: ["like", norm]})

        return _first_match(doc, {fieldname: value})
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: dedupe check")
        return None


def _first_match(doc, filters):
    if not doc.is_new():
        filters["name"] = ["!=", doc.name]
    rows = frappe.get_all(doc.doctype, filters=filters, pluck="name", limit=1)
    return rows[0] if rows else None


# --------------------------------------------------------------------------- #
# Наследование проекта в контакт (по согласованию с заказчиком)
# --------------------------------------------------------------------------- #
def inherit_project(doc, method=None):
    """
    Если у контакта не указан проект — подтянуть его из связанной организации.
    Если взять неоткуда, поле остаётся пустым (оно необязательное).
    """
    # Синхронизируем ссылку на компанию и текстовое company_name в обе стороны,
    # чтобы контакт был реально привязан к карточке организации.
    try:
        has_link = doc.meta.has_field("custom_organization")
        link = (doc.get("custom_organization") or "").strip() if has_link else ""
        company_text = (doc.get("company_name") or "").strip()

        # Название компании в файле может быть написано иначе, чем в карточке
        # («Laki d.o.o.» / «LAKI DOO»). Ищем по нормализованному названию.
        if has_link and not link and company_text:
            resolved = resolve_organization(company_text)
            if resolved:
                doc.custom_organization = resolved
                link = resolved
        # ссылка есть, но указана «как в файле» — приводим к реальной карточке
        elif has_link and link and not frappe.db.exists("CRM Organization", link):
            resolved = resolve_organization(link)
            doc.custom_organization = resolved or None
            link = resolved or ""

        if link:
            doc.company_name = link
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: link contact to organization")

    company = ((doc.get("custom_organization") if doc.meta.has_field("custom_organization")
                else None) or doc.get("company_name") or "").strip()
    if not company or not frappe.db.exists("CRM Organization", company):
        return

    # Проект и страна наследуются от компании.
    # Страна отдельно: Frappe подставляет в любое поле country системную страну
    # по умолчанию (Poland), из-за чего у сербских контактов оказывалась Польша.
    try:
        org = frappe.db.get_value("CRM Organization", company,
                                  ["custom_nexosz_project", "country"], as_dict=True) or {}
        if doc.meta.has_field("custom_nexosz_project") \
                and not doc.get("custom_nexosz_project") and org.get("custom_nexosz_project"):
            doc.custom_nexosz_project = org["custom_nexosz_project"]
        if doc.meta.has_field("country") and org.get("country"):
            default_country = frappe.db.get_single_value("System Settings", "country")
            if not doc.get("country") or doc.get("country") == default_country:
                doc.country = org["country"]
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: inherit from organization")


def inherit_project_org(doc, method=None):
    """
    Проект в организацию: если не указан — подтянуть из лида с таким же названием.
    Нужно для конвертации Lead→Deal: там создаётся организация, а проект в неё не
    прокидывается, из-за чего обязательное поле роняло конвертацию.
    """
    field = "custom_nexosz_project"
    if not doc.meta.has_field(field) or doc.get(field):
        return
    name = (doc.get("organization_name") or "").strip()
    if not name:
        return
    try:
        value = frappe.db.get_value("CRM Lead", {"organization": name}, field)
        if value:
            doc.set(field, value)
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: inherit project to organization")


# --------------------------------------------------------------------------- #
# Служебные почтовые адреса не должны превращаться в контакты
# --------------------------------------------------------------------------- #
# Frappe при разборе входящей почты автоматически заводит Contact на каждый
# адрес в письме, включая служебные (postmaster@, mailer-daemon@, quarantine@).
# Такие «контакты» засоряют базу заказчика и портят статистику.
_SYSTEM_LOCALPARTS = (
    "postmaster", "mailer-daemon", "mailerdaemon", "no-reply", "noreply",
    "donotreply", "do-not-reply", "bounce", "bounces", "quarantine",
    "abuse", "spam", "root", "daemon",
)


def is_system_address(email):
    if not email or "@" not in str(email):
        return False
    local, _, domain = str(email).strip().lower().partition("@")
    if local in _SYSTEM_LOCALPARTS or local.startswith(("mailer-daemon", "postmaster")):
        return True
    # адреса без нормального домена (localhost и т.п.)
    return "." not in domain or domain.endswith(".localhost") or domain == "localhost"


def block_system_contacts(doc, method=None):
    """doc_event на Contact: не создавать контакт для служебного адреса."""
    emails = [e.email_id for e in (doc.get("email_ids") or []) if e.email_id]
    if not emails:
        return
    if all(is_system_address(e) for e in emails):
        frappe.throw(
            f"Служебный почтовый адрес ({emails[0]}) — контакт не создаётся",
            title="Служебный адрес",
        )


# --------------------------------------------------------------------------- #
# Импорт не должен падать из-за повторяющегося названия организации
# --------------------------------------------------------------------------- #
def ensure_unique_org_name(doc, method=None):
    """
    У CRM Organization имя записи = название организации (autoname field:organization_name),
    поэтому вторая компания с тем же названием физически не вставлялась и роняла строку
    импорта. Заказчик грузит большие базы и не может знать заранее, что повторяется.

    Решение: не отбрасываем строку, а даём ей уникальное имя «Название (2)»
    и помечаем как возможный дубль — потом объединяется через merge_organizations.
    """
    name = (doc.get("organization_name") or "").strip()
    if not name or not frappe.db.exists("CRM Organization", name):
        return

    base, i = name, 2
    while frappe.db.exists("CRM Organization", f"{base} ({i})"):
        i += 1
    doc.organization_name = f"{base} ({i})"

    if doc.meta.has_field("is_possible_duplicate"):
        doc.is_possible_duplicate = 1
        doc.duplicate_of = base
        doc.duplicate_reason = f"Название «{base}» уже занято, запись сохранена как " \
                               f"«{doc.organization_name}»"


@frappe.whitelist()
def merge_organizations(primary, duplicates):
    """
    Объединить карточки компаний: все контакты, лиды, сделки, звонки и заметки
    переезжают на основную карточку, дубликаты удаляются.

    primary    — имя основной карточки (её оставляем)
    duplicates — список имён карточек-дублей (строка JSON или list)
    """
    if isinstance(duplicates, str):
        duplicates = frappe.parse_json(duplicates)
    if not frappe.db.exists("CRM Organization", primary):
        frappe.throw(f"Основная карточка «{primary}» не найдена")

    moved = {"contacts": 0, "leads": 0, "deals": 0, "calls": 0, "notes": 0}
    for dup in duplicates:
        if dup == primary or not frappe.db.exists("CRM Organization", dup):
            continue

        # контакты
        for dt, field in (("Contact", "custom_organization"),
                          ("Contact", "company_name"),
                          ("CRM Lead", "organization"),
                          ("CRM Deal", "organization")):
            if not frappe.get_meta(dt).has_field(field):
                continue
            for r in frappe.get_all(dt, filters={field: dup}, pluck="name"):
                frappe.db.set_value(dt, r, field, primary, update_modified=False)
                key = {"Contact": "contacts", "CRM Lead": "leads",
                       "CRM Deal": "deals"}[dt]
                moved[key] += 1

        # звонки и заметки, привязанные к дублю
        for dl in frappe.get_all("Dynamic Link",
                                 filters={"link_doctype": "CRM Organization",
                                          "link_name": dup},
                                 fields=["name", "parent", "parenttype"]):
            frappe.db.set_value("Dynamic Link", dl.name, "link_name", primary,
                                update_modified=False)
            if dl.parenttype == "CRM Call Log":
                moved["calls"] += 1
        for n in frappe.get_all("FCRM Note",
                                filters={"reference_doctype": "CRM Organization",
                                         "reference_docname": dup}, pluck="name"):
            frappe.db.set_value("FCRM Note", n, "reference_docname", primary,
                                update_modified=False)
            moved["notes"] += 1
        for q in frappe.get_all("Quote Request", filters={"organization": dup},
                                pluck="name"):
            frappe.db.set_value("Quote Request", q, "organization", primary,
                                update_modified=False)

        # перенести непустые поля, которых нет в основной карточке
        src = frappe.get_doc("CRM Organization", dup)
        dst = frappe.get_doc("CRM Organization", primary)
        for df in dst.meta.fields:
            if df.fieldtype in ("Section Break", "Column Break", "Tab Break", "HTML"):
                continue
            if not dst.get(df.fieldname) and src.get(df.fieldname):
                dst.set(df.fieldname, src.get(df.fieldname))
        dst.flags.ignore_mandatory = True
        dst.save(ignore_permissions=True)

        frappe.delete_doc("CRM Organization", dup, force=True,
                          ignore_permissions=True, delete_permanently=True)

    # с основной снимаем пометку дубля
    if frappe.get_meta("CRM Organization").has_field("is_possible_duplicate"):
        frappe.db.set_value("CRM Organization", primary,
                            {"is_possible_duplicate": 0, "duplicate_of": None,
                             "duplicate_reason": None}, update_modified=False)
    frappe.db.commit()
    return moved


# --------------------------------------------------------------------------- #
# Импорт контактов: email и телефон из плоских колонок
# --------------------------------------------------------------------------- #
def sync_contact_channels(doc, method=None):
    """
    У контакта Email Address / Mobile No / Phone — ВЫЧИСЛЯЕМЫЕ поля: настоящие
    значения лежат в дочерних таблицах Contact Email и Contact Phone.
    При импорте из плоского файла (колонки Email, Phone) значения записывались
    в вычисляемые поля и терялись при сохранении — контакты приходили без связи.

    Здесь переносим их в дочерние таблицы ДО того, как контроллер пересчитает
    первичные значения (поэтому хук before_validate).
    """
    try:
        emails = {(r.email_id or "").strip().lower()
                  for r in (doc.get("email_ids") or []) if r.email_id}
        for value in (doc.get("email_id"), doc.get("custom_email")):
            value = (value or "").strip()
            if value and "@" in value and value.lower() not in emails:
                doc.append("email_ids", {
                    "email_id": value,
                    "is_primary": 0 if emails else 1,
                })
                emails.add(value.lower())

        phones = {phone_tail(r.phone) for r in (doc.get("phone_nos") or []) if r.phone}
        # mobile_no → мобильный, phone → городской
        for value, is_mobile in ((doc.get("mobile_no"), 1), (doc.get("phone"), 0),
                                 (doc.get("mobile_phone"), 1),
                                 (doc.get("whatsapp_no"), 1)):
            value = (value or "").strip()
            if not value:
                continue
            tail = phone_tail(value)
            if not tail or tail in phones:
                continue
            row = {"phone": value}
            if is_mobile:
                row["is_primary_mobile_no"] = 0 if any(
                    r.get("is_primary_mobile_no") for r in (doc.get("phone_nos") or [])) else 1
            else:
                row["is_primary_phone"] = 0 if any(
                    r.get("is_primary_phone") for r in (doc.get("phone_nos") or [])) else 1
            doc.append("phone_nos", row)
            phones.add(tail)
    except Exception:
        frappe.log_error(frappe.get_traceback(), "logtex_crm: sync contact channels")


# --------------------------------------------------------------------------- #
# Поиск организации по названию с разным написанием
# --------------------------------------------------------------------------- #
_LEGAL_FORMS = (
    "d.o.o.", "doo", "d.o.o", "llc", "ltd", "ltd.", "inc", "inc.", "gmbh", "s.r.o.",
    "sp. z o.o.", "sp z oo", "sp.zo.o.", "ооо", "оао", "зао", "ип", "s.a.", "sa",
    "a.d.", "ad", "kft", "srl", "bv", "b.v.", "nv", "n.v.", "oy", "ab", "as",
)


_LEGAL_KEYS = {f.replace(".", "").replace(" ", "").lower() for f in _LEGAL_FORMS}


def normalize_org_name(name):
    """«Laki d.o.o.», «LAKI DOO», «Laki  d.o.o» → одинаковый ключ сравнения."""
    if not name:
        return ""
    v = str(name).strip().lower()
    # точки и апострофы УДАЛЯЕМ (d.o.o. -> doo), разделители заменяем пробелом
    for ch in (".", "'", "`", "\u00ab", "\u00bb", '"'):
        v = v.replace(ch, "")
    for ch in (",", "(", ")", "-", "_", "/", "\\"):
        v = v.replace(ch, " ")
    parts = [p for p in v.split() if p]
    # убираем организационно-правовую форму (ООО, LLC, d.o.o. и т.п.)
    cleaned = [p for p in parts if p not in _LEGAL_KEYS]
    return " ".join(cleaned or parts)


def resolve_organization(name):
    """
    Найти карточку компании по названию, даже если оно написано иначе.
    Возвращает имя записи CRM Organization или None.
    """
    name = (name or "").strip()
    if not name:
        return None
    # ВАЖНО: сравнение в БД регистронезависимое, поэтому берём РЕАЛЬНОЕ имя записи,
    # а не то, как компанию написали в файле (иначе ссылка укажет в пустоту).
    real = frappe.db.get_value("CRM Organization", name, "name")
    if real:
        return real
    key = normalize_org_name(name)
    if not key:
        return None
    # сравниваем по нормализованному ключу (регистр, точки, ООО/LLC/d.o.o.)
    for row in frappe.get_all("CRM Organization",
                              fields=["name", "organization_name"],
                              limit_page_length=0):
        if normalize_org_name(row.organization_name or row.name) == key:
            return row.name
    return None


@frappe.whitelist()
def find_duplicate_candidates(name):
    """
    Кандидаты на объединение с этой компанией: совпадение по названию,
    сайту, телефону или email. Используется кнопкой «Merge Duplicates».
    """
    if not frappe.db.exists("CRM Organization", name):
        return []
    doc = frappe.get_doc("CRM Organization", name)
    found = {}
    for fieldname, label, kind in CHECKS.get("CRM Organization", []):
        value = (doc.get(fieldname) or "").strip()
        if not value:
            continue
        match_name = _find_duplicate(doc, fieldname, value, kind)
        # собираем ВСЕХ совпадающих, не только первого
        norm = _normalize(value, kind)
        if not norm:
            continue
        for row in frappe.get_all("CRM Organization",
                                  filters={"name": ["!=", name]},
                                  fields=["name", fieldname], limit_page_length=0):
            other = (row.get(fieldname) or "").strip()
            if not other:
                continue
            if _normalize(other, kind) == norm:
                found.setdefault(row.name, []).append(f"{label}: {value}")
    # плюс те, кого система уже пометила ссылкой на эту карточку
    for row in frappe.get_all("CRM Organization",
                              filters={"duplicate_of": name, "name": ["!=", name]},
                              pluck="name"):
        found.setdefault(row, []).append("Помечено как дубль этой карточки")
    return [{"name": k, "reason": "; ".join(sorted(set(v)))} for k, v in found.items()]
