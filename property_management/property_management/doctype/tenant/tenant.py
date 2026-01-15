# Copyright (c) 2024, property_management and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class Tenant(Document):
	def validate(self):
		"""Auto-create Customer if not linked"""
		if not self.customer and self.tenant_name:
			# For existing tenants, check if customer already linked
			if self.name and frappe.db.exists("Tenant", self.name):
				existing_customer = frappe.db.get_value("Tenant", self.name, "customer")
				if existing_customer:
					self.customer = existing_customer
					return
			
			# Generate unique customer name to avoid duplicates
			base_name = self.tenant_name.strip()
			customer_name = self._get_unique_customer_name(base_name)
			
			# Create customer automatically
			customer = frappe.new_doc("Customer")
			customer.customer_name = customer_name
			customer.customer_type = "Individual"  # Default to Individual
			
			# Set company if available
			if self.company:
				customer.append("companies", {
					"company": self.company
				})
			
			# Add email and phone if available
			if self.email:
				customer.email_id = self.email
			if self.phone:
				customer.mobile_no = self.phone
			
			customer.insert(ignore_permissions=True)
			self.customer = customer.name
			frappe.msgprint(
				_("Customer '{0}' created automatically for Tenant").format(customer.name),
				indicator="green"
			)
	
	def _get_unique_customer_name(self, base_name):
		"""
		Generate unique customer name by appending tenant ID or number if duplicate exists
		Format: "Tenant Name (Tenant-ID)" or "Tenant Name (Tenant-ID-2)" if duplicate
		"""
		# Use tenant name/ID as identifier
		# Since Tenant uses autoname="field:tenant_name", name will be tenant_name
		tenant_id = self.name if self.name else self.tenant_name
		
		# First try: base name with tenant ID suffix to make it unique
		candidate_name = f"{base_name} (Tenant-{tenant_id})"
		
		# Check if this customer name already exists
		existing_customer = frappe.db.get_value(
			"Customer",
			{"customer_name": candidate_name},
			"name"
		)
		
		if existing_customer:
			# Check if this customer is already linked to this tenant
			linked_tenant = frappe.db.get_value(
				"Tenant",
				{"customer": existing_customer, "name": tenant_id},
				"name"
			)
			if linked_tenant:
				# This customer is already linked to this tenant, return it
				return candidate_name
			# Customer exists but linked to different tenant, need unique name
		
		if not existing_customer:
			return candidate_name
		
		# If exists and linked to different tenant, try with number suffix
		counter = 1
		while True:
			candidate_name = f"{base_name} (Tenant-{tenant_id}-{counter})"
			
			existing_customer = frappe.db.get_value(
				"Customer",
				{"customer_name": candidate_name},
				"name"
			)
			if not existing_customer:
				return candidate_name
			
			counter += 1
			# Safety limit
			if counter > 100:
				# Fallback: use timestamp
				import time
				timestamp = int(time.time())
				return f"{base_name} (Tenant-{timestamp})"














