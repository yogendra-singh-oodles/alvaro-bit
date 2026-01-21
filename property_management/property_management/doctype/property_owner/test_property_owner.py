# Copyright (c) 2026, yogendra and Contributors
# See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase


class TestPropertyOwner(FrappeTestCase):
	def test_owner_auto_creates_customer(self):
		owner = frappe.get_doc({
			"doctype": "Property Owner",
			"owner_name": "Test Owner Auto Customer",
			"status": "Active",
			"is_company": 0
		}).insert(ignore_permissions=True)

		self.assertTrue(owner.customer, "Expected Property Owner to have a linked Customer")
		self.assertTrue(frappe.db.exists("Customer", owner.customer))

		# Cleanup
		frappe.delete_doc("Property Owner", owner.name, ignore_permissions=True, force=1)

