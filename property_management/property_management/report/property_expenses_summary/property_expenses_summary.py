from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import flt, getdate, add_days, nowdate


def execute(filters=None):
	filters = filters or {}

	company = filters.get("company") or frappe.defaults.get_user_default("Company")
	from_date = getdate(filters.get("from_date") or add_days(nowdate(), -30))
	to_date = getdate(filters.get("to_date") or nowdate())

	# Map cost center → property
	props = frappe.get_all(
		"Property",
		filters={"docstatus": ["!=", 2], **({"company": company} if company else {})},
		fields=["name", "property_name", "cost_center"],
	)
	cc_to_prop = {p.cost_center: p for p in props if p.get("cost_center")}
	cost_centers = list(cc_to_prop.keys())

	columns = [
		{"label": _("Property"), "fieldname": "property", "fieldtype": "Link", "options": "Property", "width": 200},
		{"label": _("Property Name"), "fieldname": "property_name", "fieldtype": "Data", "width": 240},
		{"label": _("Cost Center"), "fieldname": "cost_center", "fieldtype": "Link", "options": "Cost Center", "width": 220},
		{"label": _("Expenses (Total)"), "fieldname": "expense_total", "fieldtype": "Currency", "width": 160},
	]

	if not cost_centers:
		return columns, [], _("No Properties with Cost Centers found. Submit Properties to auto-create Cost Centers."), None

	# Sum GL debit entries for Expense accounts by cost center.
	# Note: We prefer debit in company currency, but fall back if needed.
	rows = frappe.db.sql(
		"""
		SELECT
			gle.cost_center AS cost_center,
			SUM(
				CASE
					WHEN IFNULL(gle.debit, 0) > 0 THEN gle.debit
					ELSE IFNULL(gle.debit_in_account_currency, 0)
				END
			) AS expense_total
		FROM `tabGL Entry` gle
		INNER JOIN `tabAccount` acc ON acc.name = gle.account
		WHERE
			gle.is_cancelled = 0
			AND gle.posting_date BETWEEN %(from_date)s AND %(to_date)s
			AND acc.root_type = 'Expense'
			AND gle.cost_center IN %(cost_centers)s
			{company_clause}
		GROUP BY gle.cost_center
		ORDER BY expense_total DESC
		""".format(company_clause="AND gle.company = %(company)s" if company else ""),
		{"from_date": from_date, "to_date": to_date, "cost_centers": tuple(cost_centers), "company": company},
		as_dict=True,
	)

	data = []
	for r in rows:
		cc = r.get("cost_center")
		prop = cc_to_prop.get(cc)
		if not prop:
			continue
		data.append(
			{
				"property": prop.name,
				"property_name": prop.property_name,
				"cost_center": cc,
				"expense_total": flt(r.get("expense_total") or 0),
			}
		)

	# Simple chart: top 10 properties by expenses
	top = data[:10]
	chart = {
		"data": {
			"labels": [(d.get("property_name") or d.get("property")) for d in top],
			"datasets": [{"name": _("Expenses"), "values": [flt(d.get("expense_total")) for d in top]}],
		},
		"type": "bar",
	}

	return columns, data, None, chart

