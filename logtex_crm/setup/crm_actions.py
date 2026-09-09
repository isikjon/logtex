# -*- coding: utf-8 -*-
"""
Свои кнопки в интерфейсе CRM (не в админке).

Заказчик работает в CRM (/crm), а кнопки, добавленные для админки (/app),
там не показываются — это разные интерфейсы. CRM поддерживает собственные
действия через `CRM Form Script`: скрипт объявляет функцию setupForm и
возвращает список actions, которые появляются в шапке карточки.

Запуск: bench --site <site> execute logtex_crm.setup.crm_actions.setup_actions
"""

import frappe

SCRIPT_NAME = "Logtex — действия на карточке компании"

# ВАЖНО: скрипт выполняется через new Function(...), поэтому никаких import/export.
# Обязательно должна быть функция setupForm — по её наличию CRM решает,
# подключать скрипт или нет.
ORGANIZATION_SCRIPT = """
function setupForm({ doc, call, createToast, $dialog }) {
  return {
    actions: [
      {
        label: 'Merge Duplicates',
        onClick: async () => {
          const found = await call(
            'logtex_crm.api.dedupe.find_duplicate_candidates',
            { name: doc.name }
          );
          if (!found || !found.length) {
            createToast({
              title: 'Дублей не найдено',
              text: 'Похожих карточек для ' + doc.name + ' нет',
              icon: 'check',
              iconClasses: 'text-ink-green-3',
            });
            return;
          }
          const list = found
            .map((d) => '• ' + d.name + ' — ' + d.reason)
            .join('\\n');
          $dialog({
            title: 'Объединить дубли',
            message:
              'В карточку ' + doc.name + ' будут объединены:\\n\\n' + list +
              '\\n\\nКонтакты, лиды, сделки, звонки и запросы переедут сюда, ' +
              'пустые поля дозаполнятся, дубли удалятся.',
            actions: [
              {
                label: 'Объединить',
                variant: 'solid',
                onClick: async ({ close }) => {
                  const res = await call(
                    'logtex_crm.api.dedupe.merge_organizations',
                    { primary: doc.name, duplicates: found.map((d) => d.name) }
                  );
                  createToast({
                    title: 'Объединено',
                    text:
                      'Контактов ' + ((res && res.contacts) || 0) +
                      ', лидов ' + ((res && res.leads) || 0) +
                      ', сделок ' + ((res && res.deals) || 0),
                    icon: 'check',
                    iconClasses: 'text-ink-green-3',
                  });
                  close();
                  window.location.reload();
                },
              },
            ],
          });
        },
      },
    ],
  };
}
"""


def setup_actions():
    if not frappe.db.exists("DocType", "CRM Form Script"):
        print("  CRM Form Script не найден — пропускаю")
        return
    existing = frappe.db.get_value("CRM Form Script", SCRIPT_NAME, "name")
    doc = frappe.get_doc("CRM Form Script", existing) if existing \
        else frappe.new_doc("CRM Form Script")
    if not existing:
        doc.name = SCRIPT_NAME
    doc.dt = "CRM Organization"
    doc.view = "Form"
    doc.enabled = 1
    if doc.meta.has_field("is_standard"):
        doc.is_standard = 0
    doc.script = ORGANIZATION_SCRIPT
    doc.flags.ignore_mandatory = True
    doc.save(ignore_permissions=True) if existing else doc.insert(ignore_permissions=True)
    frappe.db.commit()
    frappe.clear_cache()
    print(f"  кнопка «Merge Duplicates» подключена к карточке компании в CRM")
    return doc.name
