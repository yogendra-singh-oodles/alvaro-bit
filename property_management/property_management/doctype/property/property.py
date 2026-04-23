# Copyright (c) 2024, property_management and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate


class Property(Document):
	def validate(self):
		# Preserve optional field values - ensure fields like notes don't get cleared
		# This is important for user experience - user input should persist
		# Only normalize truly empty strings to None, preserve whitespace-only if user entered it
		if hasattr(self, 'notes') and self.notes is not None:
			# Preserve notes value - don't clear it even if it's just whitespace
			# User may have intentionally entered whitespace
			pass

		# If this is a child property (or parent changed), mirror address + owners from parent
		self.sync_from_parent_property()
		
		# Calculate consumption for all meters
		self.calculate_meter_consumption()

		# Validate owners selection
		if not self.owned_by_company:
			if not self.owners or len(self.owners) == 0:
				frappe.throw(_("Please add at least one Owner or check 'Owned by Company'"))

			# Validate ownership percentages if provided
			total_percentage = 0
			primary_owners = 0
			for owner in self.owners:
				if owner.ownership_percentage:
					total_percentage += owner.ownership_percentage
				if owner.is_primary_owner:
					primary_owners += 1

			if total_percentage > 0 and total_percentage > 100:
				frappe.throw(_("Total ownership percentage cannot exceed 100%"))

			if primary_owners > 1:
				frappe.throw(_("Only one owner can be marked as Primary Owner"))

		# Validate total surface
		if self.total_surface and self.total_surface <= 0:
			frappe.throw(_("Total Surface must be greater than 0"))

		# Validate property type
		if not self.property_type:
			frappe.throw(_("Property Type is mandatory"))

		# Validate purchase price (optional but must be positive if provided)
		if self.purchase_price is not None and self.purchase_price < 0:
			frappe.throw(_("Purchase Price cannot be negative"))

		# Validate expenses (optional but must be positive if provided)
		if self.acquisition_taxes is not None and self.acquisition_taxes < 0:
			frappe.throw(_("Acquisition Taxes cannot be negative"))

		if self.notary_expenses is not None and self.notary_expenses < 0:
			frappe.throw(_("Notary Expenses cannot be negative"))

		if self.other_expenses is not None and self.other_expenses < 0:
			frappe.throw(_("Other Expenses cannot be negative"))

		# Validate purchase date if purchase price is provided
		if self.purchase_price and self.purchase_price > 0 and not self.purchase_date:
			frappe.msgprint(
				_("Purchase Date is recommended when Purchase Price is provided"),
				indicator="orange",
				alert=True
			)

		# Validate management fee percentage (0-100) - only for managed properties
		if not self.owned_by_company:
			if self.management_fee_percentage is not None:
				if self.management_fee_percentage < 0:
					frappe.throw(_("Management Fee Percentage cannot be negative"))
				if self.management_fee_percentage > 100:
					frappe.throw(_("Management Fee Percentage cannot exceed 100%"))

		# Derived fields used for list filters / reporting
		self.set_primary_owner()
		self.set_location()

	def sync_from_parent_property(self):
		"""When creating a child Property, auto-copy address + owners from parent.

		This is intentionally limited to:
		- new documents, or
		- existing documents where `parent_property` has changed
		so user edits on the child are not continuously overwritten.
		"""
		if not getattr(self, "parent_property", None):
			return

		# Prevent invalid/self references
		if getattr(self, "name", None) and self.parent_property == self.name:
			return

		should_sync = False

		# New doc: always sync when parent_property is provided
		try:
			if self.is_new():
				should_sync = True
		except Exception:
			# Fallback: treat unsaved docs as new
			if getattr(self, "__islocal", None):
				should_sync = True

		# Existing doc: only sync if parent_property changed
		if not should_sync and getattr(self, "name", None) and frappe.db.exists("Property", self.name):
			old_parent = frappe.db.get_value("Property", self.name, "parent_property")
			if old_parent != self.parent_property:
				should_sync = True

		if not should_sync:
			return

		parent = frappe.get_doc("Property", self.parent_property)

		# Address fields to mirror from parent
		for f in (
			"address",
			"address_line_1",
			"address_line_2",
			"city",
			"state",
			"country",
			"pincode",
			"google_places_id",
		):
			self.set(f, getattr(parent, f, None))

		# Owner mode and owners child table
		self.owned_by_company = 1 if getattr(parent, "owned_by_company", 0) else 0
		self.set("owners", [])

		if self.owned_by_company:
			return

		for row in (parent.get("owners") or []):
			self.append(
				"owners",
				{
					"property_owner": getattr(row, "property_owner", None),
					"ownership_percentage": getattr(row, "ownership_percentage", None),
					"is_primary_owner": getattr(row, "is_primary_owner", 0),
				},
			)

	def set_primary_owner(self):
		"""Set a single owner value on the Property for filtering/searching.

		Note: Owners are stored in a child table (`owners`). Frappe list filters cannot
		filter on child table fields directly, so we denormalize the selected Primary Owner
		(or fallback to the first owner).
		"""
		if self.owned_by_company:
			self.primary_owner = None
			return

		if not self.owners:
			self.primary_owner = None
			return

		primary = None
		for row in self.owners:
			if getattr(row, "is_primary_owner", 0) and getattr(row, "property_owner", None):
				primary = row.property_owner
				break

		if not primary:
			first = self.owners[0]
			primary = getattr(first, "property_owner", None)

		self.primary_owner = primary

	def set_location(self):
		"""Set a human-readable Location string based on address components."""
		parts = []
		for p in (getattr(self, "city", None), getattr(self, "state", None), getattr(self, "country", None)):
			if p and str(p).strip():
				parts.append(str(p).strip())

		self.location = ", ".join(parts) if parts else None

	def before_save(self):
		"""Auto-calculate management fee if enabled - only for managed properties"""
		if not self.owned_by_company and self.auto_calculate_fee:
			# Calculate management fee on server-side
			self.calculate_management_fee()
		
		# Update cost center is_group if it exists and property is_group changed
		if self.cost_center and self.name:
			# Check if is_group changed
			if frappe.db.exists("Property", self.name):
				old_doc = frappe.get_doc("Property", self.name)
				if old_doc.is_group != self.is_group:
					# Update cost center is_group
					try:
						cost_center_doc = frappe.get_doc("Cost Center", self.cost_center)
						cost_center_doc.is_group = 1 if self.is_group else 0
						cost_center_doc.save(ignore_permissions=True)
						frappe.msgprint(
							_("Cost Center {0} updated: Is Group = {1}").format(
								self.cost_center, "Yes" if self.is_group else "No"
							),
							indicator="blue"
						)
					except Exception as e:
						frappe.log_error(f"Error updating cost center is_group: {str(e)}", "Property Update Cost Center")

	def calculate_management_fee(self):
		"""Calculate management fee based on total rent from active rental contracts"""
		if not self.owned_by_company and self.auto_calculate_fee and self.management_fee_percentage:
			total_rent = get_total_rent(self.name)
			if total_rent:
				self.management_fee_total = (total_rent * self.management_fee_percentage) / 100
			else:
				self.management_fee_total = 0

	def on_submit(self):
		"""Create Cost Center and Items when Property is submitted"""
		if not self.cost_center:
			self.create_cost_center()

		if not self.service_item:
			self.create_service_item()

		if self.owned_by_company and not self.asset_item:
			self.create_asset_item()

	def on_cancel(self):
		"""Cancel property with cascade to children, contracts, and future payments"""
		# Get all child properties
		child_properties = frappe.get_all(
			"Property",
			filters={"parent_property": self.name},
			fields=["name", "docstatus"]
		)

		# Get all linked rental contracts
		rental_contracts = frappe.get_all(
			"Rental Contract",
			filters={"property": self.name},
			fields=["name", "docstatus", "status"]
		)

		# Get future payments (Sales Invoices and Payment Entries linked to contracts)
		future_payments = []
		for contract in rental_contracts:
			# Get Sales Invoices that might be linked to this contract
			# Check via custom field if it exists, or via items that reference the property
			invoices = []
			
			# Try custom field first (if it exists)
			try:
				# Check if custom field exists
				custom_field_exists = frappe.db.exists("Custom Field", {"dt": "Sales Invoice", "fieldname": "custom_rental_contract"})
				if custom_field_exists:
					custom_invoices = frappe.get_all(
						"Sales Invoice",
						filters={
							"docstatus": ["<", 2],
							"custom_rental_contract": contract.name
						},
						fields=["name", "docstatus"]
					)
					invoices.extend(custom_invoices)
			except Exception as e:
				frappe.log_error(f"Error checking custom field for Sales Invoice: {str(e)}", "Property Cancel Cascade")
			
			# Also check via property item in invoice
			try:
				property_doc = frappe.get_doc("Property", self.name)
				if property_doc.service_item:
					item_invoices = frappe.get_all(
						"Sales Invoice Item",
						filters={
							"item_code": property_doc.service_item
						},
						fields=["parent"],
						pluck="parent"
					)
					# Get unique invoice names
					item_invoices = list(set(item_invoices))
					for inv_name in item_invoices:
						if not any(inv.get("name") == inv_name for inv in invoices):
							try:
								inv_doc = frappe.get_doc("Sales Invoice", inv_name)
								if inv_doc.docstatus < 2:
									invoices.append({"name": inv_name, "docstatus": inv_doc.docstatus})
							except:
								pass
			except Exception as e:
				frappe.log_error(f"Error checking invoices via property item: {str(e)}", "Property Cancel Cascade")
			
			future_payments.extend([{"type": "Sales Invoice", "name": inv.get("name") or inv.name, "docstatus": inv.get("docstatus") or inv.docstatus} for inv in invoices])

			# Get Payment Entries linked to invoices
			for inv in invoices:
				try:
					inv_name = inv.get("name") or inv.name
					payment_entries = frappe.get_all(
						"Payment Entry Reference",
						filters={
							"reference_doctype": "Sales Invoice",
							"reference_name": inv_name,
							"parent": ["!=", ""]
						},
						fields=["parent"],
						pluck="parent"
					)
					for pe_name in payment_entries:
						try:
							pe_doc = frappe.get_doc("Payment Entry", pe_name)
							if pe_doc.docstatus < 2:
								future_payments.append({"type": "Payment Entry", "name": pe_name, "docstatus": pe_doc.docstatus})
						except:
							pass
				except Exception as e:
					frappe.log_error(f"Error getting payment entries for invoice {inv.get('name', 'unknown')}: {str(e)}", "Property Cancel Cascade")

		# Cancel child properties
		for child in child_properties:
			if child.docstatus == 1:  # Only cancel submitted properties
				try:
					child_doc = frappe.get_doc("Property", child.name)
					child_doc.cancel()
					frappe.msgprint(_("Cancelled child property: {0}").format(child.name))
				except Exception as e:
					frappe.log_error(f"Error cancelling child property {child.name}: {str(e)}", "Property Cancel Cascade")

		# Cancel rental contracts
		for contract in rental_contracts:
			if contract.docstatus == 1:  # Only cancel submitted contracts
				try:
					contract_doc = frappe.get_doc("Rental Contract", contract.name)
					contract_doc.cancel()
					frappe.msgprint(_("Cancelled rental contract: {0}").format(contract.name))
				except Exception as e:
					frappe.log_error(f"Error cancelling rental contract {contract.name}: {str(e)}", "Property Cancel Cascade")

		# Cancel future payments
		for payment in future_payments:
			if payment["docstatus"] == 1:  # Only cancel submitted payments
				try:
					payment_doc = frappe.get_doc(payment["type"], payment["name"])
					payment_doc.cancel()
					frappe.msgprint(_("Cancelled {0}: {1}").format(payment["type"], payment["name"]))
				except Exception as e:
					frappe.log_error(f"Error cancelling {payment['type']} {payment['name']}: {str(e)}", "Property Cancel Cascade")

	def create_cost_center(self):
		# Get property type prefix
		type_prefix = self.get_property_type_prefix()

		# Generate cost center ID
		cost_center_id = self.generate_id(type_prefix, "CC")
		# NOTE: ERPNext Cost Center autoname already prefixes cost_center_number.
		# If we include cost_center_id in cost_center_name, it becomes duplicated like:
		# "CC-XXX - CC-XXX - <Property> - <Company Abbr>"
		cost_center_name = (self.property_name or "Property").strip()

		# Get parent cost center (company root)
		company_abbr = frappe.db.get_value("Company", self.company, "abbr")
		parent_cost_center = f"{self.company} - {company_abbr}"

		# Check if parent property has cost center
		if self.parent_property:
			parent_cc = frappe.db.get_value("Property", self.parent_property, "cost_center")
			if parent_cc:
				parent_cost_center = parent_cc

		# Create cost center
		cost_center = frappe.get_doc({
			"doctype": "Cost Center",
			"cost_center_name": cost_center_name,
			"cost_center_number": cost_center_id,
			"company": self.company,
			"parent_cost_center": parent_cost_center,
			"is_group": 1 if self.is_group else 0
		})
		cost_center.insert(ignore_permissions=True)

		self.cost_center = cost_center.name
		self.cost_center_id = cost_center_id
		self.db_set("cost_center", cost_center.name)
		self.db_set("cost_center_id", cost_center_id)

	def create_service_item(self):
		"""Create Service Item for rental (ITS-H-XXX)"""
		type_prefix = self.get_property_type_prefix()
		item_code = self.generate_id(type_prefix, "ITS")
		item_name = f"{self.property_name or 'Property'} - Rental Service"

		# Get item group based on property type
		item_group = self.get_item_group()

		# Create service item
		item = frappe.get_doc({
			"doctype": "Item",
			"item_code": item_code,
			"item_name": item_name,
			"item_group": item_group,
			"stock_uom": "Nos",
			"is_stock_item": 0,
			"is_sales_item": 1,
			"is_purchase_item": 0,
			"description": f"Rental service for {self.property_name or 'Property'}"
		})
		item.insert(ignore_permissions=True)

		self.service_item = item.name
		self.db_set("service_item", item.name)

	def create_asset_item(self):
		"""Create Asset Item only if owned by company (ITA-H-XXX)"""
		if not self.owned_by_company:
			return

		type_prefix = self.get_property_type_prefix()
		item_code = self.generate_id(type_prefix, "ITA")
		item_name = f"{self.property_name or 'Property'} - Asset"

		# Get item group and asset category
		item_group = self.get_item_group()
		asset_category = self.get_asset_category()

		# Check if asset category exists, if not skip asset item creation
		if not frappe.db.exists("Asset Category", asset_category):
			frappe.msgprint(
				_("Asset Category '{0}' does not exist. Please create it manually with accounts configured. Asset Item creation skipped.").format(asset_category),
				indicator="orange",
				alert=True
			)
			return

		# Create asset item
		item = frappe.get_doc({
			"doctype": "Item",
			"item_code": item_code,
			"item_name": item_name,
			"item_group": item_group,
			"stock_uom": "Nos",
			"is_stock_item": 0,
			"is_fixed_asset": 1,
			"asset_category": asset_category,
			"is_sales_item": 0,
			"is_purchase_item": 0,
			"description": f"Fixed asset for {self.property_name or 'Property'}"
		})
		item.insert(ignore_permissions=True)

		self.asset_item = item.name
		self.db_set("asset_item", item.name)

	def get_property_type_prefix(self):
		"""Get prefix based on property type"""
		prefix_map = {
			"House": "H",
			"Apartment": "A",
			"Room": "R",
			"Building": "B",
			"Parking": "P",
			"Commerce": "C",
			"Office": "O",
			"Warehouse": "W",
			"Custom": "C",
			"Parking/Land": "L"
		}
		return prefix_map.get(self.property_type, "C")

	def generate_id(self, prefix, type_prefix):
		# Get last number for this type and prefix
		pattern = f"{type_prefix}-{prefix}-%"

		# Determine which table to query based on type_prefix
		if type_prefix == "CC":
			# Query Cost Center table
			last_id = frappe.db.sql("""
				SELECT cost_center_number FROM `tabCost Center`
				WHERE cost_center_number LIKE %s
				ORDER BY cost_center_number DESC
				LIMIT 1
			""", pattern)
		else:
			# Query Item table (for ITS, ITA, etc.)
			last_id = frappe.db.sql("""
				SELECT item_code FROM `tabItem`
				WHERE item_code LIKE %s
				ORDER BY item_code DESC
				LIMIT 1
			""", pattern)

		if last_id and last_id[0][0]:
			try:
				# Extract number from format like "CC-H-001" or "ITS-H-001"
				last_id_value = last_id[0][0].strip()
				# Split by "-" and get last part
				parts = last_id_value.split("-")
				if len(parts) >= 3:
					last_number_str = parts[-1].strip()
					last_number = int(last_number_str)
					new_number = last_number + 1
				else:
					# If format doesn't match, start from 1
					new_number = 1
			except (ValueError, IndexError):
				# If parsing fails, start from 1
				new_number = 1
		else:
			new_number = 1

		return f"{type_prefix}-{prefix}-{new_number:03d}"

	def get_item_group(self):
		"""Get Item Group based on property type"""
		group_map = {
			"House": "Residential Real Estate",
			"Apartment": "Residential Real Estate",
			"Room": "Mixed Real Estate",
			"Building": "Mixed Real Estate",
			"Parking": "Commercial Real Estate",
			"Commerce": "Commercial Real Estate",
			"Office": "Commercial Real Estate",
			"Warehouse": "Commercial Real Estate",
			"Custom": "Mixed Real Estate",
			"Parking/Land": "Parking/Land"
		}
		item_group = group_map.get(self.property_type, "Mixed Real Estate")

		# Check if item group exists, if not create it
		if not frappe.db.exists("Item Group", item_group):
			frappe.get_doc({
				"doctype": "Item Group",
				"item_group_name": item_group,
				"parent_item_group": "All Item Groups"
			}).insert(ignore_permissions=True)

		return item_group

	def get_asset_category(self):
		"""Get Asset Category based on property type"""
		category_map = {
			"House": "Residential Real Estate",
			"Apartment": "Residential Real Estate",
			"Room": "Mixed Real Estate",
			"Building": "Mixed Real Estate",
			"Parking": "Commercial Real Estate",
			"Commerce": "Commercial Real Estate",
			"Office": "Commercial Real Estate",
			"Warehouse": "Commercial Real Estate",
			"Custom": "Mixed Real Estate",
			"Parking/Land": "Custom Real Estate"
		}
		asset_category = category_map.get(self.property_type, "Mixed Real Estate")

		# Note: Asset Category must be created manually with accounts configured
		# We just return the category name - user needs to create it first
		# Asset Category requires accounts table (mandatory field)

		return asset_category

	def calculate_meter_consumption(self):
		"""Calculate consumption for all meters in the meters table"""
		if not self.meters_table:
			return

		# Get existing meter readings from database (for comparison)
		existing_readings = {}
		if self.name and frappe.db.exists("Property", self.name):
			existing_meters = frappe.get_all(
				"Property Meter",
				filters={
					"parent": self.name,
					"parenttype": "Property",
					"parentfield": "meters_table"
				},
				fields=["name", "meter_name", "meter_type", "meter_date", "meter_value"],
				order_by="meter_date asc"
			)

			# Group by meter_name and meter_type
			for meter in existing_meters:
				key = f"{meter.meter_name}_{meter.meter_type}"
				if key not in existing_readings:
					existing_readings[key] = []
				existing_readings[key].append({
					'name': meter.name,
					'date': getdate(meter.meter_date),
					'value': flt(meter.meter_value)
				})

		# Process each meter in the current document
		for meter in self.meters_table:
			# Important: meter_value is a Float; treat 0 as a valid value (use None-check)
			if (not meter.meter_name) or (not meter.meter_type) or (not meter.meter_date) or (meter.meter_value is None):
				meter.consumption = 0
				meter.previous_reading = None
				continue

			current_date = getdate(meter.meter_date)
			current_value = flt(meter.meter_value)
			key = f"{meter.meter_name}_{meter.meter_type}"

			# Find previous reading
			previous_reading = None

			# Check in current document's meters_table first (for new/unsaved meters)
			for other_meter in self.meters_table:
				# IMPORTANT: use identity check, not equality.
				# Frappe child rows can compare equal (e.g. same doctype/name state),
				# which would incorrectly skip all rows and keep consumption at 0.
				if other_meter is meter:
					continue

				if (other_meter.meter_name == meter.meter_name and
					other_meter.meter_type == meter.meter_type and
					other_meter.meter_date and other_meter.meter_value):

					other_date = getdate(other_meter.meter_date)
					if other_date < current_date:
						other_value = flt(other_meter.meter_value)
						if previous_reading is None or other_date > getdate(previous_reading.get('date', '1900-01-01')):
							previous_reading = {
								'date': other_date,
								'value': other_value
							}

			# Also check existing readings from database
			if key in existing_readings:
				for existing in existing_readings[key]:
					# Skip if this is the same meter row (by checking if name matches)
					if hasattr(meter, 'name') and meter.name and existing['name'] == meter.name:
						continue

					if existing['date'] < current_date:
						if previous_reading is None or existing['date'] > previous_reading['date']:
							previous_reading = {
								'date': existing['date'],
								'value': existing['value']
							}

			# Set previous reading and calculate consumption
			if previous_reading:
				meter.previous_reading = previous_reading['value']
				meter.consumption = current_value - previous_reading['value']
			else:
				meter.previous_reading = None
				meter.consumption = 0


@frappe.whitelist()
def get_child_properties(parent_property: str):
	"""Return child properties for rendering inside the parent Property form."""
	if not parent_property:
		return []

	children = frappe.get_all(
		"Property",
		filters={"parent_property": parent_property, "docstatus": ["!=", 2]},
		fields=["name", "property_name", "status", "docstatus", "is_group", "modified"],
		order_by="modified desc",
	)
	return children

@frappe.whitelist()
def get_total_rent(property):
	"""Get total rent from active rental contracts for a property"""
	if not property:
		return 0

	try:
		# Check if Rental Contract doctype exists
		if not frappe.db.exists("DocType", "Rental Contract"):
			frappe.log_error("Rental Contract doctype not found", "Property get_total_rent")
			return 0

		# Get active rental contracts for this property
		active_contracts = frappe.get_all(
			"Rental Contract",
			filters={
				"property": property,
				"status": "Active"
			},
			fields=["total_rent"],
			pluck="total_rent"
		)

		# Sum all total_rent values
		total_rent = sum(flt(rent) for rent in active_contracts if rent) if active_contracts else 0
		return total_rent
	except Exception as e:
		frappe.log_error(f"Error in get_total_rent: {str(e)}", "Property get_total_rent")
		# Return 0 on error to prevent breaking the form
		return 0


def backfill_property_filters():
	"""Backfill derived filter fields (`location`, `primary_owner`) for existing Properties.
	"""
	names = frappe.get_all("Property", pluck="name") or []
	for name in names:
		try:
			doc = frappe.get_doc("Property", name)
			doc.set_primary_owner()
			doc.set_location()
			doc.db_set("primary_owner", doc.primary_owner, update_modified=False)
			doc.db_set("location", doc.location, update_modified=False)
		except Exception:
			frappe.log_error(frappe.get_traceback(), "Property backfill_property_filters")


def debug_property_filter_fields(limit: int = 20):
	"""Debug helper: return a sample of Property filter fields."""
	limit = int(limit or 20)
	return frappe.get_all(
		"Property",
		fields=["name", "property_name", "primary_owner", "location", "owner"],
		limit=limit,
		order_by="modified desc",
	)
