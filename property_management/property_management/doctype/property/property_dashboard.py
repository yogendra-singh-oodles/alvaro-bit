from __future__ import annotations

import frappe


def get_data():
	data = {
		"fieldname": "property",
		"non_standard_fieldnames": {
			"Task": "custom_property",
			"Issue": "custom_property",
		},
		"transactions": [
			{
				"label": "Contracts & Utilities",
				"items": ["Rental Contract", "Utility Bill"],
			},
			{
				"label": "Management Fees",
				"items": ["Management Contract", "Management Fee Entry"],
			},
			{
				"label": "Tasks & Support",
				"items": ["Task", "Issue"],
			},
		],
	}

	# Only include Issue if ERPNext Support is installed
	try:
		if not frappe.db.exists("DocType", "Issue"):
			data["transactions"][-1]["items"].remove("Issue")
	except Exception:
		pass

	return data

