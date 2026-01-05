# Copyright (c) 2024, property_management and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class Property(Document):
	def validate(self):
		"""Validate Property data"""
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
	
	def before_save(self):
		"""Auto-calculate management fee if enabled"""
		if not self.owned_by_company and self.auto_calculate_fee:
			# Management fee calculation will be done via client script
			# This is placeholder for server-side calculation if needed
			pass
	
	def on_submit(self):
		"""Create Cost Center and Items when Property is submitted"""
		if not self.cost_center:
			self.create_cost_center()
		
		if not self.service_item:
			self.create_service_item()
		
		if self.owned_by_company and not self.asset_item:
			self.create_asset_item()
	
	def create_cost_center(self):
		"""Create Cost Center with naming convention CC-H-XXX"""
		# Get property type prefix
		type_prefix = self.get_property_type_prefix()
		
		# Generate cost center ID
		cost_center_id = self.generate_id(type_prefix, "CC")
		cost_center_name = f"{cost_center_id} - {self.property_name or 'Property'}"
		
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
		"""Generate ID with format: TYPE-PREFIX-XXX (e.g., CC-H-001)
		Works for both Cost Centers and Items based on type_prefix"""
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

@frappe.whitelist()
def get_total_rent(property):
	"""Get total rent from active rental contracts for a property"""
	if not property:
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
	total_rent = sum(active_contracts) if active_contracts else 0
	return total_rent
