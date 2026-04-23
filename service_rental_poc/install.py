import frappe

from service_rental_poc.setup.bootstrap import run_poc_bootstrap


def after_install():
	"""Configure custom fields and automation scripts for the POC."""
	run_poc_bootstrap()
	frappe.db.commit()
