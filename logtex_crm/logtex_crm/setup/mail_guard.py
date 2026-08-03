# -*- coding: utf-8 -*-
"""
Защита от бана на почтовом сервере.

Проблема: mail.amwals.us забанил IP сервера (fail2ban на стороне почтовика).
Frappe каждую минуту дёргает pull по 10 ящикам — каждая попытка обновляет бан,
поэтому он никогда не истечёт сам. Плюс это засоряет Error Log.

Решение:
  * pause()  — выключить приём на всех ящиках, чтобы бан истёк (даём почтовику остыть);
  * resume() — включить обратно, когда связь восстановилась;
  * status() — проверить связь одним подключением, без спама.

Дополнительно уменьшаем частоту опроса: 10 ящиков раз в минуту — это 10 коннектов
в минуту с одного IP, типовой триггер fail2ban. Ставим опрос раз в 15 минут.
"""
import socket

import frappe

MAIL_HOST = "mail.amwals.us"


def _reachable(port=993, timeout=8):
    try:
        with socket.create_connection((MAIL_HOST, port), timeout=timeout):
            return True
    except Exception:
        return False


def status():
    ok = _reachable()
    n_in = frappe.db.count("Email Account", {"enable_incoming": 1})
    n_out = frappe.db.count("Email Account", {"enable_outgoing": 1})
    print(f"  {MAIL_HOST}:993 доступен: {'ДА' if ok else 'НЕТ (IP забанен/недоступен)'}")
    print(f"  ящиков: приём вкл={n_in}, отправка вкл={n_out}")
    return ok


def pause():
    """Выключить приём почты (бан истечёт, Error Log перестанет засоряться)."""
    names = frappe.get_all("Email Account", filters={"enable_incoming": 1}, pluck="name")
    for n in names:
        frappe.db.set_value("Email Account", n, "enable_incoming", 0, update_modified=False)
    frappe.db.commit()
    print(f"  приём выключен на {len(names)} ящиках — ждём снятия бана")
    return names


def resume():
    """Включить приём обратно (только если сервер снова доступен)."""
    if not _reachable():
        print("  почтовый сервер ещё недоступен — приём НЕ включаю")
        return False
    names = frappe.get_all("Email Account", filters={"enable_incoming": 0}, pluck="name")
    for n in names:
        frappe.db.set_value("Email Account", n, "enable_incoming", 1, update_modified=False)
    frappe.db.commit()
    print(f"  приём включён на {len(names)} ящиках")
    return True


def throttle_pull(minutes=15):
    """Опрашивать почту раз в N минут вместо каждой минуты (меньше коннектов = нет бана)."""
    name = "frappe.email.doctype.email_account.email_account.pull"
    if not frappe.db.exists("Scheduled Job Type", {"method": name}):
        print("  задача pull не найдена")
        return
    job = frappe.get_doc("Scheduled Job Type", {"method": name})
    job.frequency = "Cron"
    job.cron_format = f"*/{minutes} * * * *"
    job.flags.ignore_permissions = True
    job.save(ignore_permissions=True)
    frappe.db.commit()
    print(f"  опрос почты: раз в {minutes} мин")


def auto_recover():
    """Для планировщика: если сервер снова доступен — вернуть приём и отправку."""
    paused = frappe.db.count("Email Account", {"enable_incoming": 0}) \
        or frappe.db.count("Email Account", {"enable_outgoing": 0})
    if paused and _reachable():
        resume_all()


def clean_error_log():
    """Подчистить спам-ошибки подключения к почте (колонки зависят от версии)."""
    meta = frappe.get_meta("Error Log")
    field = "method" if meta.has_field("method") else "error"
    names = set()
    for pattern in ("%email account%", "%_disable_broken_incoming%", "%smtp%", "%imap%"):
        names |= set(frappe.get_all("Error Log",
                                    filters={field: ["like", pattern]}, pluck="name"))
    for n in names:
        frappe.db.delete("Error Log", {"name": n})
    frappe.db.commit()
    print(f"  Error Log: удалено {len(names)} записей спама подключений")


def pause_outgoing():
    """Заморозить исходящую почту: попытки отправки тоже бьют по забаненному IP."""
    names = frappe.get_all("Email Account", filters={"enable_outgoing": 1}, pluck="name")
    for n in names:
        frappe.db.set_value("Email Account", n, "enable_outgoing", 0, update_modified=False)
    # зависшие письма в очереди — в Error, чтобы планировщик перестал их долбить
    stuck = frappe.get_all("Email Queue",
                           filters={"status": ["in", ["Not Sent", "Partially Sent"]]},
                           pluck="name")
    for n in stuck:
        frappe.db.set_value("Email Queue", n, "status", "Error", update_modified=False)
    frappe.db.commit()
    print(f"  отправка выключена на {len(names)} ящиках, снято с очереди: {len(stuck)}")


def resume_all():
    """Вернуть и приём, и отправку, когда сервер снова доступен."""
    if not _reachable():
        print("  почтовый сервер ещё недоступен — ничего не включаю")
        return False
    for n in frappe.get_all("Email Account", filters={"enable_incoming": 0}, pluck="name"):
        frappe.db.set_value("Email Account", n, "enable_incoming", 1, update_modified=False)
    for n in frappe.get_all("Email Account", filters={"enable_outgoing": 0}, pluck="name"):
        frappe.db.set_value("Email Account", n, "enable_outgoing", 1, update_modified=False)
    frappe.db.commit()
    print("  приём и отправка включены обратно")
    return True
