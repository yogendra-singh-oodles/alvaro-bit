# Copyright (c) 2024, property_management and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class RentalContract(Document):
	def validate(self):
		"""Validate rental contract"""
		# Validate rental dates
		if self.rental_from and self.rental_to:
			if self.rental_to < self.rental_from:
				frappe.throw(_("Rental To date must be after Rental From date"))
		
		# Validate amounts
		if self.basic_rent and self.basic_rent < 0:
			frappe.throw(_("Basic Rent cannot be negative"))
		
		if self.utility_costs and self.utility_costs < 0:
			frappe.throw(_("Utility Costs cannot be negative"))
		
		# Calculate total rent if auto calculate is enabled
		if self.auto_calculate_total:
			self.total_rent = flt(self.basic_rent or 0) + flt(self.utility_costs or 0)
		
		# Validate total rent
		if self.total_rent and self.total_rent < 0:
			frappe.throw(_("Total Rent cannot be negative"))
	
	def on_update(self):
		"""Update property management fee when rental contract is updated"""
		self.update_property_management_fee()
	
	def on_submit(self):
		"""Update property management fee when rental contract is submitted"""
		# Update status if needed
		if not self.status:
			self.status = "Active"
		
		# Update property management fee
		self.update_property_management_fee()
	
	def on_cancel(self):
		"""Update property management fee when rental contract is cancelled"""
		# Update property management fee
		self.update_property_management_fee()
	
	def update_property_management_fee(self):
		"""Update the management fee in the related Property"""
		if not self.property:
			return
		
		# Check if Property doctype exists
		if not frappe.db.exists("DocType", "Property"):
			return
		
		try:
			property_doc = frappe.get_doc("Property", self.property)
			
			# Only update management fee if property is not company-owned and auto-calculate is enabled
			if not property_doc.owned_by_company and property_doc.auto_calculate_fee:
				property_doc.calculate_management_fee()
				property_doc.save(ignore_permissions=True)
				frappe.db.commit()
		except Exception as e:
			# Log error but don't break the rental contract save
			frappe.log_error(
				f"Error updating management fee for Property {self.property}: {str(e)}",
				"Rental Contract Update Management Fee Error"
			)
