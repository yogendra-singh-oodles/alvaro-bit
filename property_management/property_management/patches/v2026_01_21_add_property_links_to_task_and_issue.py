from __future__ import annotations

import frappe


def _ensure_custom_field(dt: str, field: dict) -> None:
	"""Create a Custom Field if it doesn't exist (idempotent)."""
	if not frappe.db.exists("DocType", dt):
		return

	if frappe.db.exists("Custom Field", {"dt": dt, "fieldname": field.get("fieldname")}):
		return

	doc = frappe.get_doc({"doctype": "Custom Field", "dt": dt, **field})
	doc.insert(ignore_permissions=True)


def execute():
	# Task ↔ Property
	_ensure_custom_field(
		"Task",
		{
			"fieldname": "custom_property",
			"label": "Property",
			"fieldtype": "Link",
			"options": "Property",
			"insert_after": "subject",
			"reqd": 0,
			"read_only": 0,
			"hidden": 0,
			"no_copy": 0,
		},
	)

	# Issue ↔ Property (ERPNext Support)
	_ensure_custom_field(
		"Issue",
		{
			"fieldname": "custom_property",
			"label": "Property",
			"fieldtype": "Link",
			"options": "Property",
			"insert_after": "subject",
			"reqd": 0,
			"read_only": 0,
			"hidden": 0,
			"no_copy": 0,
		},
	)

	frappe.db.commit()

