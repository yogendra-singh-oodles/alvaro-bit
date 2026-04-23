from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import flt


def execute(filters=None):
	filters = filters or {}

	company = filters.get("company") or frappe.defaults.get_user_default("Company")
	as_of_date = filters.get("as_of_date")  # optional (future)

	# Base filters: ignore cancelled
	base_filters = {"docstatus": ["!=", 2]}
	if company:
		base_filters["company"] = company

	# Note: Property has a manual `status` field; "Rented Out" is treated as occupied.
	total = frappe.db.count("Property", filters=base_filters) or 0
	rented = frappe.db.count("Property", filters={**base_filters, "status": "Rented Out"}) or 0
	vacant = frappe.db.count("Property", filters={**base_filters, "status": "Vacant"}) or 0

	occupancy_rate = (flt(rented) / flt(total) * 100.0) if total else 0.0

	columns = [
		{"label": _("Company"), "fieldname": "company", "fieldtype": "Link", "options": "Company", "width": 220},
		{"label": _("Total Properties"), "fieldname": "total", "fieldtype": "Int", "width": 140},
		{"label": _("Rented Out"), "fieldname": "rented", "fieldtype": "Int", "width": 120},
		{"label": _("Vacant"), "fieldname": "vacant", "fieldtype": "Int", "width": 120},
		{"label": _("Occupancy Rate (%)"), "fieldname": "occupancy_rate", "fieldtype": "Percent", "width": 160},
	]

	data = [
		{
			"company": company,
			"total": total,
			"rented": rented,
			"vacant": vacant,
			"occupancy_rate": occupancy_rate,
		}
	]

	chart = {
		"data": {
			"labels": [_("Rented Out"), _("Vacant"), _("Other")],
			"datasets": [
				{
					"name": _("Properties"),
					"values": [
						rented,
						vacant,
						max(total - rented - vacant, 0),
					],
				}
			],
		},
		"type": "donut",
	}

	# Provide a friendly message in case there are no properties yet
	message = None
	if total == 0:
		message = _("No Properties found for the selected Company.")

	return columns, data, message, chart

