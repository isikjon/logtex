# -*- coding: utf-8 -*-
import frappe
from frappe.model.document import Document


class LogtexCRMSettings(Document):
    def get_password_safe(self, fieldname):
        """Вернуть расшифрованный пароль или None (без исключения, если пусто)."""
        try:
            return self.get_password(fieldname, raise_exception=False)
        except Exception:
            return None

    def resolve_number_map(self, phone):
        """
        По входящему/исходящему номеру вернуть строку маппинга (Project, Entity, Agent).
        Матчинг по самому длинному совпавшему префиксу/DID. None — если не найдено.
        """
        if not phone:
            return None
        digits = _only_plus_digits(phone)
        best, best_len = None, -1
        for row in (self.number_map or []):
            # точный DID имеет приоритет
            if row.did_number and _only_plus_digits(row.did_number) == digits:
                return row
            prefix = _only_plus_digits(row.phone_prefix or "")
            if prefix and digits.startswith(prefix) and len(prefix) > best_len:
                best, best_len = row, len(prefix)
        return best


def _only_plus_digits(value):
    value = (value or "").strip()
    keep = [c for c in value if c.isdigit()]
    plus = "+" if value.startswith("+") else ""
    return plus + "".join(keep)
