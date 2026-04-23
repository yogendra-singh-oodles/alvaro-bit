# Copyright (c) 2024, property_management and contributors
# For license information, please see license.txt

"""
Accounting Flow for Managed Rent Collection

This module implements the accounting flow as per PDF requirements:
- Step A: When tenant pays rent → Debit: Cash/Bank, Credit: Client Funds Payable
- Step B: Charge management fee → Debit: Client Funds Payable, Credit: Property Management Fees Earned
- Step C: Pay remaining balance to owner → Debit: Client Funds Payable, Credit: Cash/Bank

Hooks are registered in hooks.py to trigger on Sales Invoice and Payment Entry submit.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate
from frappe.model.document import Document

from property_management.property_management.management_fee.engine import apply_fees_on_rent_collected


def _doctype_has_field(doctype: str, fieldname: str) -> bool:
	"""Safe meta check (works even if doctype/field differs across ERPNext versions)."""
	try:
		return frappe.get_meta(doctype).has_field(fieldname)
	except Exception:
		return False


def _get_property_dimensions(property_doc) -> dict:
	"""
	Optional accounting dimensions to carry along with transactions.
	Property holds these fields; we only apply them where the target doctype supports them.
	"""
	# Start with common fields used in this app (and common ERPNext setups)
	dims = {
		"project": getattr(property_doc, "project", None),
		"branch": getattr(property_doc, "branch", None),
		"department": getattr(property_doc, "department", None),
	}

	# Extend with ERPNext Accounting Dimensions (if configured)
	try:
		from erpnext.accounts.doctype.accounting_dimension.accounting_dimension import get_dimensions

		dimension_filters, _defaults_map = get_dimensions(with_cost_center_and_project=True)
		for d in dimension_filters or []:
			fieldname = getattr(d, "fieldname", None) or (d.get("fieldname") if isinstance(d, dict) else None)
			if not fieldname:
				continue
			# Skip cost_center here (handled explicitly)
			if fieldname == "cost_center":
				continue
			val = getattr(property_doc, fieldname, None)
			if val:
				dims[fieldname] = val
	except Exception:
		# If ERPNext isn't present or dimensions aren't configured, keep base dims
		pass

	return dims


def _apply_dimensions_to_je_account_row(row: dict, property_doc) -> dict:
	"""Apply dimensions to a Journal Entry Account row dict if fields exist."""
	dims = _get_property_dimensions(property_doc)
	for fieldname, value in dims.items():
		if not value:
			continue
		if _doctype_has_field("Journal Entry Account", fieldname):
			row[fieldname] = value
	return row


def _mark_installment_paid_from_payment_entry(payment_entry_doc, sales_invoice_name: str) -> None:
	"""
	If Sales Invoice is linked to a Rental Contract (custom_rental_contract),
	mark the matching installment as Paid and store payment entry reference.
	"""
	try:
		if not sales_invoice_name or not frappe.db.exists("Sales Invoice", sales_invoice_name):
			return

		if not _doctype_has_field("Sales Invoice", "custom_rental_contract"):
			return

		contract_name = frappe.db.get_value("Sales Invoice", sales_invoice_name, "custom_rental_contract")
		if not contract_name or not frappe.db.exists("Rental Contract", contract_name):
			return

		contract = frappe.get_doc("Rental Contract", contract_name)
		updated = False
		for inst in (contract.installments_table or []):
			if getattr(inst, "sales_invoice", None) == sales_invoice_name:
				if hasattr(inst, "status"):
					inst.status = "Paid"
				if hasattr(inst, "payment_entry"):
					inst.payment_entry = payment_entry_doc.name
				updated = True

		if updated:
			contract.save(ignore_permissions=True)
			frappe.db.commit()

	except Exception as e:
		frappe.log_error(
			f"Error marking installment paid from Payment Entry {payment_entry_doc.name}: {str(e)}",
			"Rental Installment Payment Update Error"
		)


def handle_rent_collection_from_sales_invoice(doc, method):
	"""
	Handle rent collection when Sales Invoice is submitted.
	This creates Journal Entry for Step A: Rent Collection
	"""
	if doc.is_return or doc.docstatus != 1:
		return

	# Only treat Sales Invoice submit as "collected" if it is POS / paid on submit.
	# For normal invoices, rent is collected on Payment Entry submit.
	if not getattr(doc, "is_pos", 0) and flt(getattr(doc, "paid_amount", 0)) <= 0:
		return
	
	# Check if this invoice contains property rental items
	property_items = get_property_rental_items(doc)
	if not property_items:
		# Log for debugging
		frappe.log_error(
			f"No property rental items found in Sales Invoice {doc.name}. Items: {[i.item_code for i in (doc.items or [])]}",
			"Rent Collection Debug"
		)
		return
	
	# Process each property rental item
	for item in property_items:
		property_name = get_property_from_item(item.item_code)
		if not property_name:
			frappe.log_error(
				f"Property not found for item {item.item_code} in Sales Invoice {doc.name}",
				"Rent Collection Debug"
			)
			continue
		
		try:
			property_doc = frappe.get_doc("Property", property_name)
		except Exception as e:
			frappe.log_error(
				f"Error loading Property {property_name}: {str(e)}",
				"Rent Collection Error"
			)
			continue
		
		# Only process managed properties (not company-owned)
		if property_doc.owned_by_company:
			frappe.msgprint(
				_("Property {0} is company-owned. Rent collection Journal Entry skipped (only for managed properties).").format(property_doc.name),
				indicator="blue"
			)
			continue
		
		# Get accounting settings
		accounting_settings = get_accounting_settings(doc.company)
		if not accounting_settings:
			frappe.msgprint(
				_("Property Accounting Settings not found for company {0}. Please configure in Property Management > Property Accounting Settings.").format(doc.company),
				indicator="orange",
				alert=True
			)
			frappe.log_error(
				f"Property Accounting Settings not found for company {doc.company}",
				"Rent Collection Accounting Error"
			)
			continue
		
		# Calculate rent amount for this item
		rent_amount = flt(item.base_amount) or flt(item.amount)
		
		if rent_amount <= 0:
			frappe.log_error(
				f"Rent amount is 0 or negative for item {item.item_code} in Sales Invoice {doc.name}",
				"Rent Collection Debug"
			)
			continue
		
		# Step A: Create Journal Entry for rent collection
		# Debit: Cash/Bank, Credit: Client Funds Payable
		create_rent_collection_journal_entry(
			doc=doc,
			property_doc=property_doc,
			accounting_settings=accounting_settings,
			rent_amount=rent_amount,
			item=item
		)


def handle_rent_collection_from_payment_entry(doc, method):
	"""
	Handle rent collection when Payment Entry is submitted.
	This creates Journal Entry for Step A: Rent Collection
	"""
	if doc.docstatus != 1 or doc.payment_type != "Receive":
		return
	
	# Check if payment is against Sales Invoice with property rental items
	if not doc.references:
		return
	
	property_invoices = []
	for ref in doc.references:
		if ref.reference_doctype == "Sales Invoice" and ref.reference_name:
			invoice = frappe.get_doc("Sales Invoice", ref.reference_name)
			property_items = get_property_rental_items(invoice)
			if property_items:
				property_invoices.append({
					"invoice": invoice,
					"items": property_items,
					"amount": flt(ref.allocated_amount)
				})
	
	if not property_invoices:
		return
	
	# Process each property invoice
	for inv_data in property_invoices:
		invoice = inv_data["invoice"]
		items = inv_data["items"]
		payment_amount = inv_data["amount"]
		
		for item in items:
			property_name = get_property_from_item(item.item_code)
			if not property_name:
				continue
			
			property_doc = frappe.get_doc("Property", property_name)
			
			# Only process managed properties
			if property_doc.owned_by_company:
				continue
			
			# Get accounting settings
			accounting_settings = get_accounting_settings(doc.company)
			if not accounting_settings:
				continue
			
			# Calculate proportional rent amount
			total_invoice_amount = flt(invoice.grand_total)
			item_amount = flt(item.base_amount) or flt(item.amount)
			proportional_rent = (item_amount / total_invoice_amount) * payment_amount if total_invoice_amount > 0 else 0
			
			if proportional_rent <= 0:
				continue
			
			# Step A: Create Journal Entry for rent collection
			create_rent_collection_journal_entry(
				doc=doc,
				property_doc=property_doc,
				accounting_settings=accounting_settings,
				rent_amount=proportional_rent,
				item=item,
				payment_entry=doc
			)

		# Update Rental Contract installment status (if invoice is linked to contract)
		_mark_installment_paid_from_payment_entry(doc, invoice.name)


def create_rent_collection_journal_entry(doc, property_doc, accounting_settings, rent_amount, item, payment_entry=None):
	"""
	Step A: Create Journal Entry when rent is collected
	Debit: Cash/Bank Account
	Credit: Client Funds Payable Account
	"""
	try:
		# Get bank account (from payment entry or settings)
		bank_account = None
		if payment_entry:
			bank_account = payment_entry.paid_to or payment_entry.paid_from
		if not bank_account:
			bank_account = accounting_settings.default_bank_account
		
		if not bank_account:
			# Try to get default bank account from company
			try:
				company_doc = frappe.get_doc("Company", doc.company)
				# Try to get default bank account from company settings
				bank_accounts = frappe.get_all(
					"Account",
					filters={
						"company": doc.company,
						"account_type": "Bank",
						"is_group": 0
					},
					fields=["name"],
					limit=1
				)
				if bank_accounts:
					bank_account = bank_accounts[0].name
			except:
				pass
		
		if not bank_account:
			frappe.msgprint(
				_("Bank account not found for rent collection. Please set Default Bank Account in Property Accounting Settings or Company settings."),
				indicator="orange",
				alert=True
			)
			frappe.log_error(
				f"Bank account not found for rent collection. Property: {property_doc.name}, Company: {doc.company}",
				"Rent Collection Accounting Error"
			)
			return
		
		# Create Journal Entry
		journal_entry = frappe.new_doc("Journal Entry")
		journal_entry.posting_date = getdate(nowdate())
		journal_entry.company = doc.company
		journal_entry.voucher_type = "Journal Entry"
		journal_entry.user_remark = f"Rent Collection - Property: {property_doc.name}, Invoice: {doc.name}"
		
		# Debit: Bank Account
		debit_row = {
			"account": bank_account,
			"debit_in_account_currency": rent_amount,
			"cost_center": property_doc.cost_center,
			"reference_type": doc.doctype,
			"reference_name": doc.name
		}
		journal_entry.append("accounts", _apply_dimensions_to_je_account_row(debit_row, property_doc))
		
		# Credit: Client Funds Payable
		credit_row = {
			"account": accounting_settings.client_funds_payable_account,
			"credit_in_account_currency": rent_amount,
			"cost_center": property_doc.cost_center,
			"party_type": "Customer" if doc.doctype == "Sales Invoice" else None,
			"party": doc.customer if doc.doctype == "Sales Invoice" else None
		}
		journal_entry.append("accounts", _apply_dimensions_to_je_account_row(credit_row, property_doc))
		
		journal_entry.save(ignore_permissions=True)
		journal_entry.submit()
		
		frappe.msgprint(
			_("Journal Entry {0} created for rent collection of {1}").format(
				journal_entry.name, frappe.format(rent_amount, {"fieldtype": "Currency"})
			),
			indicator="green"
		)
		
		# Step B: Apply management fee rules (JE or Sales Invoice, VAT-aware) based on collected rent
		apply_fees_on_rent_collected(
			property_doc=property_doc,
			company=doc.company,
			rent_amount=rent_amount,
			source_doc=doc if not payment_entry else payment_entry
		)
		
	except Exception as e:
		frappe.log_error(
			f"Error creating rent collection Journal Entry: {str(e)}\nProperty: {property_doc.name}",
			"Rent Collection Accounting Error"
		)
		frappe.msgprint(
			_("Error creating Journal Entry for rent collection. Check Error Log for details."),
			indicator="orange"
		)


def create_management_fee_journal_entry(property_doc, accounting_settings, rent_amount, original_doc):
	"""
	Step B: Create Journal Entry for management fee deduction
	Debit: Client Funds Payable Account
	Credit: Property Management Fees Earned Account
	"""
	try:
		# Calculate management fee
		if not property_doc.management_fee_percentage or property_doc.management_fee_percentage <= 0:
			return
		
		# Calculate fee based on this rent amount (proportional)
		management_fee = (rent_amount * flt(property_doc.management_fee_percentage)) / 100
		
		if management_fee <= 0:
			return
		
		# Create Journal Entry
		journal_entry = frappe.new_doc("Journal Entry")
		journal_entry.posting_date = getdate(nowdate())
		journal_entry.company = original_doc.company
		journal_entry.voucher_type = "Journal Entry"
		journal_entry.user_remark = f"Management Fee - Property: {property_doc.name}, Invoice: {original_doc.name}"
		
		# Debit: Client Funds Payable (reduces liability)
		debit_row = {
			"account": accounting_settings.client_funds_payable_account,
			"debit_in_account_currency": management_fee,
			"cost_center": property_doc.cost_center
		}
		journal_entry.append("accounts", _apply_dimensions_to_je_account_row(debit_row, property_doc))
		
		# Credit: Property Management Fees Earned (income)
		credit_row = {
			"account": accounting_settings.property_management_fees_account,
			"credit_in_account_currency": management_fee,
			"cost_center": property_doc.cost_center
		}
		journal_entry.append("accounts", _apply_dimensions_to_je_account_row(credit_row, property_doc))
		
		journal_entry.save(ignore_permissions=True)
		journal_entry.submit()
		
		frappe.msgprint(
			_("Management Fee Journal Entry {0} created for {1}").format(
				journal_entry.name, frappe.format(management_fee, {"fieldtype": "Currency"})
			),
			indicator="green"
		)
		
	except Exception as e:
		frappe.log_error(
			f"Error creating management fee Journal Entry: {str(e)}\nProperty: {property_doc.name}",
			"Management Fee Accounting Error"
		)


@frappe.whitelist()
def create_owner_payment_journal_entry(property, owner, amount, payment_date=None, bank_account=None):
	"""
	Step C: Create Journal Entry to pay remaining balance to owner
	Debit: Client Funds Payable Account
	Credit: Cash/Bank Account
	
	This is called manually or via a button in Property form.
	"""
	try:
		property_doc = frappe.get_doc("Property", property)
		
		if property_doc.owned_by_company:
			frappe.throw(_("Cannot create owner payment for company-owned properties"))
		
		# Get accounting settings
		accounting_settings = get_accounting_settings(property_doc.company)
		if not accounting_settings:
			frappe.throw(_("Property Accounting Settings not found for company {0}").format(property_doc.company))
		
		# Validate required accounts
		if not accounting_settings.client_funds_payable_account:
			frappe.throw(_("Client Funds Payable Account not set in Property Accounting Settings for company {0}").format(property_doc.company))
		
		# Get bank account
		if not bank_account:
			bank_account = accounting_settings.default_bank_account
		
		if not bank_account:
			frappe.throw(_("Bank account not specified. Please set in Property Accounting Settings or provide in the form."))
		
		# Get owner details (optional - for reference)
		try:
			owner_doc = frappe.get_doc("Property Owner", owner)
			owner_name = owner_doc.owner_name or owner
		except Exception:
			owner_name = owner
		
		# Get cost center (use property's cost center or fallback to company default)
		cost_center = property_doc.cost_center
		if not cost_center:
			cost_center = frappe.get_cached_value("Company", property_doc.company, "cost_center")
		
		# Create Journal Entry
		journal_entry = frappe.new_doc("Journal Entry")
		journal_entry.posting_date = getdate(payment_date) if payment_date else getdate(nowdate())
		journal_entry.company = property_doc.company
		journal_entry.voucher_type = "Journal Entry"
		journal_entry.user_remark = f"Owner Payment - Property: {property_doc.name}, Owner: {owner_name}"
		
		# Debit: Client Funds Payable (reduces liability)
		debit_row = {
			"account": accounting_settings.client_funds_payable_account,
			"debit_in_account_currency": flt(amount),
			"cost_center": cost_center
		}
		journal_entry.append("accounts", _apply_dimensions_to_je_account_row(debit_row, property_doc))
		
		# Credit: Bank Account (money leaving)
		credit_row = {
			"account": bank_account,
			"credit_in_account_currency": flt(amount),
			"cost_center": cost_center
		}
		journal_entry.append("accounts", _apply_dimensions_to_je_account_row(credit_row, property_doc))
		
		journal_entry.save(ignore_permissions=True)
		journal_entry.submit()
		
		frappe.msgprint(
			_("Owner Payment Journal Entry {0} created for {1}").format(
				journal_entry.name, frappe.format(amount, {"fieldtype": "Currency"})
			),
			indicator="green"
		)
		
		return journal_entry.name
		
	except Exception as e:
		frappe.log_error(
			f"Error creating owner payment Journal Entry: {str(e)}\nProperty: {property}",
			"Owner Payment Accounting Error"
		)
		frappe.throw(_("Error creating owner payment Journal Entry: {0}").format(str(e)))


@frappe.whitelist()
def create_owner_payments_split(property, amount, payment_date=None, bank_account=None):
	"""
	Create owner payments split across all owners based on ownership_percentage.

	- If percentages are missing/zero, splits equally.
	- Returns list of created Journal Entry names.
	"""
	property_doc = frappe.get_doc("Property", property)
	if property_doc.owned_by_company:
		frappe.throw(_("Cannot create owner payments for company-owned properties"))

	if not property_doc.owners:
		frappe.throw(_("No owners found on Property {0}").format(property))

	# Build allocations
	allocs = []
	total_pct = 0
	for row in (property_doc.owners or []):
		if not row.property_owner:
			continue
		pct = flt(getattr(row, "ownership_percentage", 0)) or 0
		if pct > 0:
			total_pct += pct
		allocs.append({"owner": row.property_owner, "pct": pct})

	if not allocs:
		frappe.throw(_("No valid owners found on Property {0}").format(property))

	if total_pct <= 0:
		# equal split
		each = flt(100.0 / len(allocs))
		for a in allocs:
			a["pct"] = each
	else:
		# normalize to 100
		for a in allocs:
			a["pct"] = (flt(a["pct"]) / total_pct) * 100.0 if flt(a["pct"]) > 0 else 0

	created = []
	for a in allocs:
		pct = flt(a["pct"])
		if pct <= 0:
			continue
		owner_amount = flt(amount) * pct / 100.0
		if owner_amount <= 0:
			continue
		je_name = create_owner_payment_journal_entry(
			property=property,
			owner=a["owner"],
			amount=owner_amount,
			payment_date=payment_date,
			bank_account=bank_account
		)
		if je_name:
			created.append(je_name)

	return created


def get_property_rental_items(doc):
	"""
	Get items from Sales Invoice that are property rental service items.
	Service items follow pattern: ITS-{TYPE}-XXX
	"""
	if not doc.items:
		return []
	
	property_items = []
	for item in doc.items:
		if item.item_code and item.item_code.startswith("ITS-"):
			property_items.append(item)
	
	return property_items


def get_property_from_item(item_code):
	"""
	Get Property name from service item code.
	Item code format: ITS-{TYPE}-XXX
	We need to find Property that has this service_item
	"""
	if not item_code or not item_code.startswith("ITS-"):
		return None
	
	try:
		properties = frappe.get_all(
			"Property",
			filters={"service_item": item_code},
			fields=["name"],
			limit=1
		)
		
		if properties:
			return properties[0].name
	except Exception:
		pass
	
	return None


def get_accounting_settings(company):
	"""
	Get Property Accounting Settings for the company.
	Property Accounting Settings is a single doctype, so we check company match.
	"""
	try:
		if not frappe.db.exists("Property Accounting Settings", "Property Accounting Settings"):
			return None
		
		settings = frappe.get_doc("Property Accounting Settings", "Property Accounting Settings")
		# Check if settings exist and are for this company
		if settings.company == company:
			return settings
	except Exception as e:
		frappe.log_error(f"Error getting accounting settings: {str(e)}", "Accounting Settings Error")
	
	return None

