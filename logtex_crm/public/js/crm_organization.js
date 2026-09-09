// Кнопка объединения дублей на карточке компании и в списке компаний.
// Механизм объединения живёт на сервере (dedupe.merge_organizations),
// здесь только вызов и выбор карточек.

function logtexMerge(primary, onDone) {
	frappe.call({
		method: "logtex_crm.api.dedupe.find_duplicate_candidates",
		args: { name: primary },
		freeze: true,
		freeze_message: __("Looking for duplicates…"),
		callback: (r) => {
			const rows = r.message || [];
			if (!rows.length) {
				frappe.msgprint({
					title: __("No duplicates"),
					message: __("Похожих карточек для {0} не найдено", [primary]),
					indicator: "green",
				});
				return;
			}
			const d = new frappe.ui.Dialog({
				title: __("Merge into {0}", [primary]),
				size: "large",
				fields: [
					{
						fieldtype: "HTML", fieldname: "hint",
						options: `<p style="margin-bottom:8px">${__(
							"Отмеченные карточки будут объединены с <b>{0}</b>. " +
							"Контакты, лиды, сделки, звонки, заметки и запросы переедут " +
							"на неё, пустые поля дозаполнятся, дубли удалятся.", [primary])}</p>`,
					},
					{
						fieldtype: "Table", fieldname: "dups", cannot_add_rows: true,
						in_place_edit: false, data: rows.map((x) => ({
							selected: 1, org: x.name, reason: x.reason,
						})),
						get_data: () => rows.map((x) => ({
							selected: 1, org: x.name, reason: x.reason,
						})),
						fields: [
							{ fieldtype: "Check", fieldname: "selected", label: __("Merge"),
							  in_list_view: 1, columns: 1 },
							{ fieldtype: "Data", fieldname: "org", label: __("Organization"),
							  in_list_view: 1, columns: 4, read_only: 1 },
							{ fieldtype: "Data", fieldname: "reason", label: __("Why"),
							  in_list_view: 1, columns: 6, read_only: 1 },
						],
					},
				],
				primary_action_label: __("Merge"),
				primary_action() {
					const picked = (d.get_value("dups") || [])
						.filter((r2) => r2.selected).map((r2) => r2.org);
					if (!picked.length) {
						frappe.msgprint(__("Отметьте хотя бы одну карточку"));
						return;
					}
					frappe.confirm(
						__("Объединить {0} карточек в {1}? Действие необратимо.",
							[picked.length, primary]),
						() => {
							frappe.call({
								method: "logtex_crm.api.dedupe.merge_organizations",
								args: { primary: primary, duplicates: picked },
								freeze: true,
								freeze_message: __("Merging…"),
								callback: (res) => {
									const m = res.message || {};
									frappe.show_alert({
										message: __("Объединено. Контактов {0}, лидов {1}, сделок {2}, звонков {3}",
											[m.contacts || 0, m.leads || 0, m.deals || 0, m.calls || 0]),
										indicator: "green",
									});
									d.hide();
									if (onDone) onDone();
								},
							});
						}
					);
				},
			});
			d.show();
		},
	});
}

frappe.ui.form.on("CRM Organization", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Merge Duplicates"), () => {
			logtexMerge(frm.doc.name, () => frm.reload_doc());
		});
		if (frm.doc.is_possible_duplicate) {
			frm.dashboard.set_headline(
				__("Похоже на дубль{0}. Нажмите «Merge Duplicates», чтобы объединить.",
					[frm.doc.duplicate_of ? ` — ${frm.doc.duplicate_of}` : ""])
			);
		}
	},
});
