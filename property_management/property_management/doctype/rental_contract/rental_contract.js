// Copyright (c) 2024, property_management and contributors
// For license information, please see license.txt

frappe.ui.form.on('Rental Contract', {
	refresh: function (frm) {
		// Ensure total_rent behaves correctly based on auto_calculate_total
		if (frm.doc.auto_calculate_total) {
			frm.set_df_property('total_rent', 'read_only', 1);
			frm.trigger('calculate_total_rent');
		} else {
			frm.set_df_property('total_rent', 'read_only', 0);
		}
		
		// Handle installments table visibility
		if (frm.doc.generate_installments) {
			frm.set_df_property('installment_frequency', 'hidden', 0);
			frm.set_df_property('installments_table', 'hidden', 0);
		} else {
			frm.set_df_property('installment_frequency', 'hidden', 1);
			frm.set_df_property('installments_table', 'hidden', 1);
		}

		// Future payments: create Sales Invoices from installments
		if (frm.doc.docstatus === 1 && frm.doc.generate_installments && (frm.doc.installments_table || []).length) {
			frm.add_custom_button(__('Create Future Sales Invoices'), () => {
				frappe.call({
					method: 'property_management.property_management.doctype.rental_contract.rental_contract.create_future_sales_invoices',
					args: {
						rental_contract: frm.doc.name
					},
					freeze: true,
					freeze_message: __('Creating Sales Invoices...')
				}).then(r => {
					const msg = (r && r.message && r.message.message) ? r.message.message : __('Done');
					frappe.msgprint({ message: msg, indicator: 'green', title: __('Future Invoices') });
					frm.reload_doc();
				});
			});
		}
	},

	property: function (frm) {
		// Property selection handler - can be extended if needed
		if (frm.doc.property) {
			// Property selected, any custom logic can go here
		}
	},

	basic_rent: function (frm) {
		// Recalculate when basic rent changes
		if (frm.doc.auto_calculate_total) {
			frm.trigger('calculate_total_rent');
		}
	},

	utility_costs: function (frm) {
		// Recalculate when utility costs change
		if (frm.doc.auto_calculate_total) {
			frm.trigger('calculate_total_rent');
		}
	},

	auto_calculate_total: function (frm) {
		// Toggle between auto and manual mode
		if (frm.doc.auto_calculate_total) {
			frm.set_df_property('total_rent', 'read_only', 1);
			frm.trigger('calculate_total_rent');
		} else {
			frm.set_df_property('total_rent', 'read_only', 0);
		}
	},

	calculate_total_rent: function (frm) {
		// Total Rent = Basic Rent + Utility Costs
		const basic = flt(frm.doc.basic_rent) || 0;
		const utilities = flt(frm.doc.utility_costs) || 0;
		const total = basic + utilities;
		frm.set_value('total_rent', total);
	},

	generate_installments: function (frm) {
		// Toggle installment generation
		if (frm.doc.generate_installments) {
			frm.set_df_property('installment_frequency', 'hidden', 0);
			frm.set_df_property('installments_table', 'hidden', 0);
			// Trigger generation if dates and amount are set
			if (frm.doc.rental_from && frm.doc.rental_to && frm.doc.total_rent) {
				// Save to trigger server-side generation
				frm.save();
			}
		} else {
			frm.set_df_property('installment_frequency', 'hidden', 1);
			frm.set_df_property('installments_table', 'hidden', 1);
			// Clear installments table
			frm.clear_table('installments_table');
		}
	},

	installment_frequency: function (frm) {
		// Regenerate installments when frequency changes
		if (frm.doc.generate_installments && frm.doc.rental_from && frm.doc.rental_to && frm.doc.total_rent) {
			frm.save();
		}
	},

	rental_from: function (frm) {
		// Regenerate installments when dates change
		if (frm.doc.generate_installments && frm.doc.rental_to && frm.doc.total_rent) {
			frm.save();
		}
	},

	rental_to: function (frm) {
		// Regenerate installments when dates change
		if (frm.doc.generate_installments && frm.doc.rental_from && frm.doc.total_rent) {
			frm.save();
		}
	},

	total_rent: function (frm) {
		// Regenerate installments when total rent changes
		if (frm.doc.generate_installments && frm.doc.rental_from && frm.doc.rental_to) {
			frm.save();
		}
	}

});














