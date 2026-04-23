from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate


def execute(filters=None):
	filters = filters or {}

	company = filters.get("company") or frappe.defaults.get_user_default("Company")
	only_overdue = int(filters.get("only_overdue") or 0)
	today = getdate(nowdate())

	columns = [
		{"label": _("Property"), "fieldname": "property", "fieldtype": "Link", "options": "Property", "width": 200},
		{"label": _("Sales Invoice"), "fieldname": "sales_invoice", "fieldtype": "Link", "options": "Sales Invoice", "width": 170},
		{"label": _("Tenant / Customer"), "fieldname": "customer", "fieldtype": "Link", "options": "Customer", "width": 220},
		{"label": _("Due Date"), "fieldname": "due_date", "fieldtype": "Date", "width": 120},
		{"label": _("Outstanding Amount"), "fieldname": "outstanding_amount", "fieldtype": "Currency", "width": 170},
	]

	# Identify rental invoices by item_code prefix ITS- and map item_code → Property via Property.service_item
	# We join Sales Invoice Item to Property.
	company_clause = "AND si.company = %(company)s" if company else ""
	overdue_clause = "AND si.due_date < %(today)s" if only_overdue else ""

	rows = frappe.db.sql(
		f"""
		SELECT
			p.name AS property,
			si.name AS sales_invoice,
			si.customer AS customer,
			si.due_date AS due_date,
			si.outstanding_amount AS outstanding_amount
		FROM `tabSales Invoice` si
		INNER JOIN `tabSales Invoice Item` sii ON sii.parent = si.name
		INNER JOIN `tabProperty` p ON p.service_item = sii.item_code
		WHERE
			si.docstatus = 1
			AND IFNULL(si.outstanding_amount, 0) > 0
			AND sii.item_code LIKE 'ITS-%'
			{company_clause}
			{overdue_clause}
		GROUP BY si.name, p.name
		ORDER BY si.due_date ASC, si.outstanding_amount DESC
		""",
		{"company": company, "today": today},
		as_dict=True,
	)

	data = [
		{
			"property": r.get("property"),
			"sales_invoice": r.get("sales_invoice"),
			"customer": r.get("customer"),
			"due_date": r.get("due_date"),
			"outstanding_amount": flt(r.get("outstanding_amount") or 0),
		}
		for r in rows
	]

	# Chart: top 10 properties by outstanding amount
	agg = {}
	for d in data:
		agg[d["property"]] = agg.get(d["property"], 0) + flt(d["outstanding_amount"])

	top = sorted(agg.items(), key=lambda x: x[1], reverse=True)[:10]
	chart = {
		"data": {
			"labels": [t[0] for t in top],
			"datasets": [{"name": _("Outstanding"), "values": [flt(t[1]) for t in top]}],
		},
		"type": "bar",
	}

	return columns, data, None, chart

