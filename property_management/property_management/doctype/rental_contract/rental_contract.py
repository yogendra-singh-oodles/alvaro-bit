# Copyright (c) 2024, property_management and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate, add_months, add_years, nowdate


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

		# NOTE:
		# `total_rent` in this doctype is calculated as Basic Rent + Utility Costs.
		# That represents the rent amount *per billing period* (typically monthly),
		# not the total for the entire contract duration. So we should NOT divide it
		# by number of installments.
		#
		# For quarterly/yearly, we bill multiple months at once (3/12).
		multiplier = 1
		if increment_months == 3:
			multiplier = 3
		elif increment_months == 12:
			multiplier = 12

		installment_amount = flt(self.total_rent) * multiplier

		# Generate installments by stepping dates (no day-based approximation)
		current_date = start_date
		while current_date <= end_date:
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

		# Auto create future Sales Invoices if enabled
		if getattr(self, "auto_create_sales_invoices", 0) and getattr(self, "generate_installments", 0):
			try:
				create_future_sales_invoices(self.name)
			except Exception:
				# Don't block submit - log and continue
				frappe.log_error(f"Failed to auto-create future Sales Invoices for Rental Contract {self.name}", "Rental Contract Auto Invoices")
	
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


@frappe.whitelist()
def create_future_sales_invoices(rental_contract: str):
	"""
	Create future Sales Invoices based on Rental Contract installments.

	- Creates one Sales Invoice per installment (Draft)
	- Links Sales Invoice to installment row (sales_invoice) and sets status to 'Invoiced'
	- Sets cost_center and (if present) accounting dimensions from Property (project/branch/department)
	"""
	if not rental_contract:
		frappe.throw(_("Rental Contract is required"))

	contract = frappe.get_doc("Rental Contract", rental_contract)

	if contract.docstatus != 1:
		frappe.throw(_("Please submit the Rental Contract before creating future Sales Invoices"))

	if not contract.property or not contract.tenant:
		frappe.throw(_("Please set Property and Tenant in the Rental Contract"))

	if not contract.generate_installments or not contract.installments_table:
		frappe.throw(_("No installments found. Please enable 'Generate Installments' and save the contract first."))

	property_doc = frappe.get_doc("Property", contract.property)
	tenant_doc = frappe.get_doc("Tenant", contract.tenant)

	if not tenant_doc.customer:
		# Tenant.validate should auto-create, but handle edge case
		tenant_doc.save(ignore_permissions=True)

	customer = tenant_doc.customer
	if not customer:
		frappe.throw(_("Customer not found for Tenant. Please open Tenant and save to auto-create Customer."))

	if not property_doc.service_item:
		frappe.throw(_("Property Service Item not found. Please submit the Property to auto-create the rental service item."))

	company = property_doc.company
	if not company:
		frappe.throw(_("Company not found on Property."))

	created = []
	skipped = 0

	# Determine if Sales Invoice has the custom field
	si_has_contract_field = False
	try:
		si_has_contract_field = frappe.get_meta("Sales Invoice").has_field("custom_rental_contract")
	except Exception:
		si_has_contract_field = False

	# Meta checks for optional dimension fields
	def _has_field(doctype, fieldname):
		try:
			return frappe.get_meta(doctype).has_field(fieldname)
		except Exception:
			return False

	# Apply common + ERPNext Accounting Dimensions (if configured)
	def _get_dimension_fieldnames():
		fieldnames = set(["project", "branch", "department"])
		try:
			from erpnext.accounts.doctype.accounting_dimension.accounting_dimension import get_dimensions
			dimension_filters, _defaults = get_dimensions(with_cost_center_and_project=True)
			for d in dimension_filters or []:
				fn = getattr(d, "fieldname", None) or (d.get("fieldname") if isinstance(d, dict) else None)
				if fn:
					fieldnames.add(fn)
		except Exception:
			pass
		return sorted(fieldnames)

	dimension_fieldnames = _get_dimension_fieldnames()
	si_dimension_fields = {fn: _has_field("Sales Invoice", fn) for fn in dimension_fieldnames}
	sii_has_cost_center = _has_field("Sales Invoice Item", "cost_center")
	sii_dimension_fields = {fn: _has_field("Sales Invoice Item", fn) for fn in dimension_fieldnames}

	# Only create invoices for future installments (>= today)
	today = getdate(nowdate())

	for inst in contract.installments_table:
		# Skip cancelled / already linked
		if getattr(inst, "status", None) == "Cancelled":
			skipped += 1
			continue
		if getattr(inst, "sales_invoice", None):
			skipped += 1
			continue

		inst_date = getdate(inst.installment_date) if inst.installment_date else None
		if not inst_date or inst_date < today:
			# only future installments
			skipped += 1
			continue

		amount = flt(inst.installment_amount or 0)
		if amount <= 0:
			skipped += 1
			continue

		si = frappe.new_doc("Sales Invoice")
		si.customer = customer
		si.company = company
		si.posting_date = inst_date
		si.due_date = inst_date
		si.remarks = f"Rental payment for {contract.property} (Contract: {contract.name})"

		if si_has_contract_field:
			si.custom_rental_contract = contract.name

		# Optional dimensions from Property (generic)
		for fn in dimension_fieldnames:
			if not si_dimension_fields.get(fn):
				continue
			val = getattr(property_doc, fn, None)
			if val:
				setattr(si, fn, val)

		item_row = {
			"item_code": property_doc.service_item,
			"qty": 1,
			"rate": amount,
			"amount": amount,
		}
		if sii_has_cost_center and property_doc.cost_center:
			item_row["cost_center"] = property_doc.cost_center
		for fn in dimension_fieldnames:
			if not sii_dimension_fields.get(fn):
				continue
			# Skip cost_center here (handled above)
			if fn == "cost_center":
				continue
			val = getattr(property_doc, fn, None)
			if val:
				item_row[fn] = val
		si.append("items", item_row)

		si.insert(ignore_permissions=True)

		# Update installment row
		inst.sales_invoice = si.name
		if hasattr(inst, "status"):
			inst.status = "Invoiced"

		created.append(si.name)

	contract.save(ignore_permissions=True)
	frappe.db.commit()

	return {
		"created": created,
		"skipped": skipped,
		"message": _("Created {0} Sales Invoices. Skipped {1} installments.").format(len(created), skipped)
	}
