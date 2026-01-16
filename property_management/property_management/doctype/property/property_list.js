// Copyright (c) 2026, property_management and contributors
// For license information, please see license.txt

frappe.listview_settings["Property"] = {
	add_fields: ["status", "location", "primary_owner"],
	get_indicator: function (doc) {
		const colors = {
			Vacant: "green",
			"In Renovation": "orange",
			Rehabilitation: "orange",
			"Not Available": "gray",
			"Rented Out": "blue",
		};

		const status = doc.status || __("Unknown");
		return [__(status), colors[status] || "gray", `status,=,${status}`];
	},
};

