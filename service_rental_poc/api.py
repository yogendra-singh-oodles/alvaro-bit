import frappe


@frappe.whitelist()
def create_invoice_from_sales_order(sales_order: str) -> str:
	"""Create and submit Sales Invoice from a Sales Order."""
	from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice

	si = make_sales_invoice(sales_order)
	si.due_date = si.posting_date or frappe.utils.nowdate()
	si.insert(ignore_permissions=True)
	try:
		si.submit()
	except Exception:
		# Keep invoice in draft if accounting masters are incomplete on the site.
		pass
	return si.name


@frappe.whitelist()
def create_payment_entry_for_invoice(sales_invoice: str) -> dict:
	"""Create a draft payment entry for a sales invoice."""
	if not frappe.db.exists("Sales Invoice", sales_invoice):
		frappe.throw(f"Sales Invoice {sales_invoice} not found.")

	outstanding_amount = frappe.db.get_value("Sales Invoice", sales_invoice, "outstanding_amount") or 0
	existing_ref = frappe.db.get_value(
		"Payment Entry Reference",
		{"reference_doctype": "Sales Invoice", "reference_name": sales_invoice},
		"parent",
	)

	if existing_ref:
		return {"status": "existing", "payment_entry": existing_ref}

	if outstanding_amount <= 0:
		return {"status": "already_paid", "payment_entry": None}

	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

	pe = get_payment_entry("Sales Invoice", sales_invoice)
	try:
		pe.insert(ignore_permissions=True)
		return {"status": "created", "payment_entry": pe.name}
	except Exception:
		# Re-check in case another transaction created it.
		existing_ref = frappe.db.get_value(
			"Payment Entry Reference",
			{"reference_doctype": "Sales Invoice", "reference_name": sales_invoice},
			"parent",
		)
		if existing_ref:
			return {"status": "existing", "payment_entry": existing_ref}
		raise
