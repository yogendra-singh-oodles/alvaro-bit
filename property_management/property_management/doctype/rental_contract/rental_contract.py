# Copyright (c) 2024, property_management and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate, add_months, add_years, date_diff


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
		
		# Generate installments if enabled
		if self.generate_installments and self.rental_from and self.rental_to and self.total_rent:
			self.generate_payment_installments()
	
	def generate_payment_installments(self):
		"""Generate payment installments based on frequency"""
		if not self.generate_installments or not self.rental_from or not self.rental_to or not self.total_rent:
			return
		
		# Clear existing installments if regenerating
		self.installments_table = []
		
		start_date = getdate(self.rental_from)
		end_date = getdate(self.rental_to)
		
		# Determine increment based on frequency
		if self.installment_frequency == "Monthly":
			increment_months = 1
		elif self.installment_frequency == "Quarterly":
			increment_months = 3
		elif self.installment_frequency == "Yearly":
			increment_months = 12
		else:
			increment_months = 1
		
		# Calculate number of installments
		total_days = date_diff(end_date, start_date)
		if increment_months == 1:
			# Approximate months
			num_installments = int((total_days / 30) + 1)
		elif increment_months == 3:
			num_installments = int((total_days / 90) + 1)
		elif increment_months == 12:
			num_installments = int((total_days / 365) + 1)
		else:
			num_installments = 1
		
		# Calculate installment amount
		installment_amount = flt(self.total_rent) / num_installments if num_installments > 0 else self.total_rent
		
		# Generate installments
		current_date = start_date
		installment_num = 1
		
		while current_date <= end_date and installment_num <= num_installments:
			installment = self.append("installments_table", {
				"installment_date": current_date,
				"installment_amount": installment_amount,
				"status": "Pending"
			})
			
			# Move to next installment date
			if increment_months == 1:
				current_date = add_months(current_date, 1)
			elif increment_months == 3:
				current_date = add_months(current_date, 3)
			elif increment_months == 12:
				current_date = add_years(current_date, 1)
			
			installment_num += 1
		
		# Adjust last installment to account for rounding
		if len(self.installments_table) > 0:
			total_installment_amount = sum(flt(inst.installment_amount) for inst in self.installments_table)
			if total_installment_amount != self.total_rent:
				# Adjust last installment
				diff = flt(self.total_rent) - total_installment_amount
				self.installments_table[-1].installment_amount = flt(self.installments_table[-1].installment_amount) + diff
	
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
