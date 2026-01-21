# Copyright (c) 2024, property_management and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class PropertyOwner(Document):
	def validate(self):
		"""Auto-create Customer if not linked (needed for owner-paid management fee invoices)."""
		if not self.customer and self.owner_name:
			# For existing owners, preserve the existing linked customer
			if self.name and frappe.db.exists("Property Owner", self.name):
				existing_customer = frappe.db.get_value("Property Owner", self.name, "customer")
				if existing_customer:
					self.customer = existing_customer
					return

			base_name = (self.owner_name or "").strip()
			if not base_name:
				return

			customer_name = self._get_unique_customer_name(base_name)

			customer = frappe.new_doc("Customer")
			customer.customer_name = customer_name
			customer.customer_type = "Company" if getattr(self, "is_company", 0) else "Individual"

			# Attach company row if present
			if getattr(self, "company", None):
				customer.append("companies", {"company": self.company})

			# Contact data
			if getattr(self, "email", None):
				customer.email_id = self.email
			if getattr(self, "phone", None):
				customer.mobile_no = self.phone

			customer.insert(ignore_permissions=True)
			self.customer = customer.name

			# Silent during install; otherwise notify
			if not getattr(frappe.flags, "in_install", False):
				frappe.msgprint(
					_("Customer '{0}' created automatically for Property Owner").format(customer.name),
					indicator="green"
				)

	def _get_unique_customer_name(self, base_name: str) -> str:
		"""Generate unique customer_name to avoid duplicates across owners."""
		owner_id = self.name if self.name else base_name
		candidate_name = f"{base_name} (Owner-{owner_id})"

		existing = frappe.db.get_value("Customer", {"customer_name": candidate_name}, "name")
		if not existing:
			return candidate_name

		counter = 1
		while True:
			candidate_name = f"{base_name} (Owner-{owner_id}-{counter})"
			existing = frappe.db.get_value("Customer", {"customer_name": candidate_name}, "name")
			if not existing:
				return candidate_name
			counter += 1
			if counter > 100:
				import time
				return f"{base_name} (Owner-{int(time.time())})"














