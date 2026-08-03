# -*- coding: utf-8 -*-
"""Включить исходящую почту (SMTP) на всех ящиках — netcup разблокировал 25/465/587.

Поля ставим напрямую (db.set_value), БЕЗ save(), чтобы не дёргать SMTP-логин на
каждом ящике: почтовый сервер mail.amwals.us лимитирует частые подключения с одного IP.
Проверку делаем ОДНИМ тестовым письмом позже (test_send), когда лимит остынет.

Запуск: bench --site <site> execute logtex_crm.setup.enable_outgoing.run
Тест:   bench --site <site> execute logtex_crm.setup.enable_outgoing.test_send
"""
import frappe

SMTP_HOST = "mail.amwals.us"
SMTP_PORT = "587"          # submission + STARTTLS
DEFAULT_OUTGOING = "ng@nggroupng.com"


def run():
    accounts = frappe.get_all("Email Account",
                              filters={"email_id": ["like", "%@%"]},
                              fields=["name", "email_id"])
    print("=== настраиваю SMTP-отправку (без обращения к серверу) ===")
    for a in accounts:
        frappe.db.set_value("Email Account", a.name, {
            "enable_outgoing": 1,
            "smtp_server": SMTP_HOST,
            "smtp_port": SMTP_PORT,
            "use_tls": 1,                 # STARTTLS на 587 (исходящий)
            "use_ssl_for_outgoing": 0,    # НЕ SSL (это отдельное поле от IMAP use_ssl)
            "use_ssl": 1,                 # входящий IMAP как был (993 SSL) — не ломаем
            "default_outgoing": 1 if a.email_id == DEFAULT_OUTGOING else 0,
        }, update_modified=False)
        print(f"  {a.email_id}: настроен" +
              (" [default outgoing]" if a.email_id == DEFAULT_OUTGOING else ""))
    frappe.db.commit()
    print("=== готово. Проверка — enable_outgoing.test_send (позже) ===")


def test_send(to_addr="info@amwals.us"):
    """Отправить одно тестовое письмо, чтобы убедиться, что SMTP реально шлёт."""
    try:
        frappe.sendmail(
            recipients=[to_addr],
            subject="Logtex CRM — проверка исходящей почты",
            message="Тестовое письмо из CRM. Если пришло — отправка работает.",
            now=True,
        )
        print(f"  test_send -> {to_addr}: SMTP принял письмо, ошибок нет")
    except Exception as e:
        print(f"  test_send -> {to_addr}: FAIL {type(e).__name__}: {str(e)[:200]}")


def smtp_login_probe(email="ng@nggroupng.com"):
    """Разовая проверка: принимает ли сервер логин ящика (1 подключение)."""
    import smtplib
    from frappe.utils.password import get_decrypted_password
    pw = get_decrypted_password("Email Account",
                                frappe.db.get_value("Email Account",
                                                    {"email_id": email}, "name"),
                                "password")
    try:
        s = smtplib.SMTP(SMTP_HOST, int(SMTP_PORT), timeout=15)
        s.ehlo(); s.starttls(); s.ehlo(); s.login(email, pw); s.quit()
        print(f"  {email}: LOGIN OK")
    except Exception as e:
        print(f"  {email}: {type(e).__name__}: {str(e)[:160]}")
