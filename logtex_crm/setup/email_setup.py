# -*- coding: utf-8 -*-
"""Завести сотрудников и почтовые ящики (входящая почта, IMAP).

Пароли ящиков в коде НЕ хранятся: они лежат в файле mail_accounts.local.json
рядом с проектом (он в .gitignore). Формат: {"адрес": "пароль", ...}.
Образец — mail_accounts.example.json.
"""
import json
import os

import frappe
import random
import string


def _load_passwords():
    """Пароли ящиков из локального файла или переменной окружения."""
    path = os.environ.get("LOGTEX_MAIL_CREDS") or os.path.join(
        os.path.dirname(frappe.get_app_path("logtex_crm")), "mail_accounts.local.json")
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        frappe.throw(
            "Не найден файл с паролями ящиков. Положите mail_accounts.local.json "
            f"(см. mail_accounts.example.json) по пути {path} "
            "или укажите переменную LOGTEX_MAIL_CREDS.")

IMAP_HOST = "mail.amwals.us"

# сотрудники: email(логин=ящик), имя, добавочный, пароль ящика
EMPLOYEES = [
    ("ng@nggroupng.com", "NG", "100"),
    ("wh@amwals.us", "SL", "101"),
    ("splm@nggroupng.com", "Mg", "102"),
    ("inpv@amwals.us", "Lisa", "103"),
    ("otgv@habafoods.com", "Kate", "104"),
]
# общие ящики (без сотрудника)
SHARED = [
    "info@amwals.us",
    "info@habafoods.com",
    "info@luxpau.com",
    "info@nggroupng.com",
    "sales@alphagenv.com",
]


def _genpw():
    return "".join(random.choice(string.ascii_letters + string.digits) for _ in range(12))


def _make_user(email, first_name):
    if frappe.db.exists("User", email):
        return None
    pw = _genpw()
    u = frappe.new_doc("User")
    u.email = email
    u.first_name = first_name
    u.send_welcome_email = 0          # SMTP заблокирован — без письма
    u.new_password = pw
    u.flags.no_welcome_mail = True
    u.append("roles", {"role": "Sales User"})
    u.flags.ignore_permissions = True
    u.insert(ignore_permissions=True)
    return pw


def _make_email_account(email, password, is_default=False):
    name = "Logtex " + email
    if frappe.db.exists("Email Account", {"email_id": email}):
        return "exists"
    acc = frappe.new_doc("Email Account")
    acc.email_account_name = name
    acc.email_id = email
    acc.password = password
    acc.enable_incoming = 1
    acc.use_imap = 1
    acc.email_server = IMAP_HOST
    acc.incoming_port = 993
    acc.use_ssl = 1
    acc.enable_outgoing = 0            # SMTP заблокирован netcup, включим позже
    acc.default_incoming = 1 if is_default else 0
    acc.initial_sync_count = 100
    acc.email_sync_option = "UNSEEN"   # тянем только непрочитанные, без завала
    # IMAP требует хотя бы одну папку. append_to пустой — письма НЕ плодят лиды,
    # а становятся перепиской (Communication), привязанной к существующим контактам.
    acc.append("imap_folder", {"folder_name": "INBOX", "append_to": None})
    acc.flags.ignore_permissions = True
    try:
        acc.insert(ignore_permissions=True)
        return "ok"
    except Exception as e:
        return "FAIL: " + str(e)[:120]


def run():
    creds = _load_passwords()
    print("=== USERS ===")
    creds = []
    for email, name, ext in EMPLOYEES:
        pw = _make_user(email, name)
        creds.append((email, name, ext, pw or "(уже был)"))
        print(f"  {name} ({ext}) {email}: пароль={pw or 'уже был'}")

    print("=== EMAIL ACCOUNTS (входящие) ===")
    first = True
    for email, name, ext in EMPLOYEES:
        st = _make_email_account(email, creds.get(email), is_default=first)
        first = False
        print(f"  {email}: {st}")
    for email in SHARED:
        st = _make_email_account(email, creds.get(email))
        print(f"  {email}: {st}")

    frappe.db.commit()
    print("=== ЛОГИНЫ СОТРУДНИКОВ (передать) ===")
    for email, name, ext, pw in creds:
        print(f"  {name} доб.{ext}: {email} / {pw}")
