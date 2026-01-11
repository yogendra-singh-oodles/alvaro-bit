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

});














