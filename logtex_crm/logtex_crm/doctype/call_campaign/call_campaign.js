// Call Campaign — кнопка запуска исходящего обзвона (ТЗ п.5).
frappe.ui.form.on("Call Campaign", {
	refresh(frm) {
		if (frm.is_new()) return;

		const label = frm.doc.status === "Running" ? __("Restart Calls") : __("Start Calls");
		frm.add_custom_button(label, () => {
			if (!(frm.doc.leads || []).length) {
				frappe.msgprint(__("Add numbers to the table before starting."));
				return;
			}
			frappe.confirm(
				__("Start calling {0} numbers via Retell?", [frm.doc.leads.length]),
				() => {
					frappe.call({
						method: "logtex_crm.logtex_crm.doctype.call_campaign.call_campaign.launch",
						args: { campaign: frm.doc.name },
						freeze: true,
						freeze_message: __("Sending to Retell…"),
						callback: (r) => {
							if (r.message) {
								frappe.show_alert({
									message: __("Tasks started: ") + (r.message.tasks || 0),
									indicator: "green",
								});
								frm.reload_doc();
							}
						},
					});
				}
			);
		}).addClass("btn-primary");

		// Сбор номеров по фильтру.
		// ВАЖНО: подписи и варианты берём ИЗ САМИХ ПОЛЕЙ источника (df.label / df.options).
		// Ничего не дублируем в коде — поэтому фильтры всегда называются ровно так же,
		// как поля в карточке CRM (Type, Field, Industry, Status, Product Category…).
		frm.add_custom_button(__("Collect Numbers by Filter"), () => {
			const SOURCES = ["CRM Organization", "CRM Lead", "CRM Deal", "Contact"];
			const FILTERS = [
				"country",
				"industry",
				"counterparty_type",
				"business_field",
				"product_category",
				"account_status",
				"custom_nexosz_project",
			];
			let d;

			const buildFields = (source) => {
				const fields = [
					{
						fieldname: "source_doctype", label: __("Source Doctype"), fieldtype: "Select",
						options: SOURCES.join("\n"), default: source, reqd: 1,
						description: __("Calling companies from the database is the usual case"),
						onchange() {
							const v = this.get_value();
							if (v && v !== source) {
								d.hide();
								open(v);
							}
						},
					},
				];
				const meta = frappe.get_meta(source);
				const metaFields = (meta && meta.fields) || [];
				FILTERS.forEach((fieldname) => {
					const df = metaFields.find((f) => f.fieldname === fieldname);
					if (!df) return;
					if (df.fieldtype === "Link") {
						fields.push({
							fieldname, label: df.label, fieldtype: "Link", options: df.options,
						});
					} else if (df.fieldtype === "Select" && df.options) {
						fields.push({
							fieldname, label: df.label, fieldtype: "Select", options: df.options,
						});
					}
				});
				return fields;
			};

			const open = (source) => {
				// метаданные источника нужны, чтобы взять подписи и варианты полей
				frappe.model.with_doctype(source, () => {
					d = new frappe.ui.Dialog({
						title: __("Add Numbers to Campaign"),
						fields: buildFields(source),
						primary_action_label: __("Add"),
						primary_action(values) {
							frappe.call({
								method: "logtex_crm.logtex_crm.doctype.call_campaign.call_campaign.populate_from_filter",
								args: {
									campaign: frm.doc.name,
									source_doctype: values.source_doctype,
									project: values.custom_nexosz_project || null,
									account_status: values.account_status || null,
									country: values.country || null,
									industry: values.industry || null,
									product_category: values.product_category || null,
									counterparty_type: values.counterparty_type || null,
									business_field: values.business_field || null,
								},
								freeze: true,
								freeze_message: __("Collecting numbers…"),
								callback: (r) => {
									if (r.message) {
										frappe.show_alert({
											message: __("Numbers added: {0} (total {1})",
												[r.message.added, r.message.total]),
											indicator: r.message.added ? "green" : "orange",
										});
										d.hide();
										frm.reload_doc();
									}
								},
							});
						},
					});
					d.show();
				});
			};

			open("CRM Organization");
		});
	},
});
