# -*- coding: utf-8 -*-
"""
Связанные документы на карточках (раздел Connections в админке).

Зачем: Quote Request хранит ссылку на компанию/контакт, но с самой карточки
компании этих запросов не было видно — связь есть в данных, а в интерфейсе нет.
Отсюда впечатление, что «запрос не привязался». Здесь выводим их явно.
"""


def _dash(fieldname, label="Logtex"):
    return {
        "fieldname": fieldname,
        "transactions": [
            {"label": "Logtex", "items": ["Quote Request"]},
        ],
    }


def organization_dashboard(data=None):
    return {
        "fieldname": "organization",
        "non_standard_fieldnames": {
            "Contact": "custom_organization",
            "CRM Call Log": "reference_docname",
        },
        "transactions": [
            {"label": "Запросы и звонки", "items": ["Quote Request"]},
            {"label": "Люди", "items": ["Contact"]},
        ],
    }


def contact_dashboard(data=None):
    return {
        "fieldname": "contact",
        "transactions": [
            {"label": "Запросы", "items": ["Quote Request"]},
        ],
    }


def deal_dashboard(data=None):
    return {
        "fieldname": "converted_deal",
        "transactions": [
            {"label": "Запросы", "items": ["Quote Request"]},
        ],
    }
