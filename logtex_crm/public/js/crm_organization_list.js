// Массовое объединение: отметить компании в списке и слить в одну.
frappe.listview_settings["CRM Organization"] = {
	onload(listview) {
		listview.page.add_actions_menu_item(__("Merge Duplicates"), () => {
			const picked = listview.get_checked_items(true);
			if (picked.length < 2) {
				frappe.msgprint(__("Отметьте минимум две компании: первая станет основной"));
				return;
			}
			const d = new frappe.ui.Dialog({
				title: __("Merge Organizations"),
				fields: [
					{ fieldtype: "Select", fieldname: "primary", label: __("Keep this one"),
					  options: picked.join("\n"), default: picked[0], reqd: 1,
					  description: __("Остальные будут объединены с ней и удалены") },
				],
				primary_action_label: __("Merge"),
				primary_action(values) {
					const dups = picked.filter((x) => x !== values.primary);
					frappe.confirm(
						__("Объединить {0} карточек в {1}?", [dups.length, values.primary]),
						() => {
							frappe.call({
								method: "logtex_crm.api.dedupe.merge_organizations",
								args: { primary: values.primary, duplicates: dups },
								freeze: true,
								freeze_message: __("Merging…"),
								callback: (res) => {
									const m = res.message || {};
									frappe.show_alert({
										message: __("Объединено. Контактов {0}, лидов {1}, сделок {2}",
											[m.contacts || 0, m.leads || 0, m.deals || 0]),
										indicator: "green",
									});
									d.hide();
									listview.refresh();
								},
							});
						}
					);
				},
			});
			d.show();
		}, false);
	},
};
