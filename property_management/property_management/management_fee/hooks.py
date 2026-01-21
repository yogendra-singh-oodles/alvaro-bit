import frappe

from property_management.property_management.management_fee.engine import (
	apply_fees_on_contract_start,
	generate_monthly_scheduled_fees,
	apply_fees_on_purchase_invoice,
)


def on_rental_contract_submit(doc, method=None):
	# apply letting/onboarding (one-off) fees
	try:
		apply_fees_on_contract_start(doc)
	except Exception:
		frappe.log_error(frappe.get_traceback(), "Management Fee (Contract Start) Hook Error")


def on_purchase_invoice_submit(doc, method=None):
	# apply maintenance management fee rules
	try:
		apply_fees_on_purchase_invoice(doc)
	except Exception:
		frappe.log_error(frappe.get_traceback(), "Management Fee (Purchase Invoice) Hook Error")


def on_monthly_scheduler():
	try:
		generate_monthly_scheduled_fees()
	except Exception:
		frappe.log_error(frappe.get_traceback(), "Management Fee (Monthly Scheduler) Error")

