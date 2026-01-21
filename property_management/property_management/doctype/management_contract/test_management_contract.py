# Copyright (c) 2026, yogendra and Contributors
# See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase


class TestManagementContract(FrappeTestCase):
	def test_end_date_must_be_after_start_date(self):
		# Ensure a company + property exist
		if not frappe.db.exists("Company", "Test Company"):
			frappe.get_doc({
				"doctype": "Company",
				"company_name": "Test Company",
				"abbr": "TC",
				"default_currency": "INR",
				"country": "India"
			}).insert(ignore_permissions=True)

		prop = frappe.get_doc({
			"doctype": "Property",
			"property_name": "Test Property For Management Contract",
			"property_type": "House",
			"company": "Test Company",
			"status": "Vacant",
			"address": "123 Test Street",
			"total_surface": 100.0,
			"owned_by_company": 1
		}).insert(ignore_permissions=True)

		contract = frappe.get_doc({
			"doctype": "Management Contract",
			"naming_series": "MGT-CONT-",
			"company": "Test Company",
			"property": prop.name,
			"status": "Draft",
			"start_date": "2026-01-10",
			"end_date": "2026-01-01",
			"default_invoiced_to": "Landlord",
			"default_posting_method": "Sales Invoice",
		})

		with self.assertRaises(frappe.ValidationError):
			contract.insert(ignore_permissions=True)

		# Cleanup
		frappe.delete_doc("Property", prop.name, ignore_permissions=True, force=1)

