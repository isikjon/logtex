// Quote Request — кнопка ручной конвертации в Deal (ТЗ п.7).
frappe.ui.form.on("Quote Request", {
	refresh(frm) {
		if (frm.is_new()) return;

		if (!frm.doc.converted_deal && frm.doc.status !== "Отклонён") {
			frm.add_custom_button(__("Конвертировать в Deal"), () => {
				frappe.confirm(
					__("Создать CRM Deal (Sales, стадия «Quote/Sample Sent») из этого запроса?"),
					() => {
						frappe.call({
							method: "logtex_crm.logtex_crm.doctype.quote_request.quote_request.convert_to_deal",
							args: { quote_request: frm.doc.name },
							freeze: true,
							freeze_message: __("Создаю сделку…"),
							callback: (r) => {
								if (r.message) {
									frappe.show_alert({ message: __("Создана сделка ") + r.message, indicator: "green" });
									frm.reload_doc();
								}
							},
						});
					}
				);
			}).addClass("btn-primary");
		}

		if (frm.doc.converted_deal) {
			frm.add_custom_button(__("Открыть сделку"), () => {
				frappe.set_route("app", "crm-deal", frm.doc.converted_deal);
			});
		}
	},
});
