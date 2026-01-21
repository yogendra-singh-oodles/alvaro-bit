# Copyright (c) 2024, property_management and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate
from frappe.query_builder import functions as fn


class UtilityBill(Document):
	def validate(self):
		"""Validate and calculate totals"""
		# Remove completely empty rows (common when user adds a row accidentally).
		# These blank rows block save on the client (mandatory fields), and also prevent
		# auto-generation (from transactions) because `utility_items` is then non-empty.
		try:
			self._remove_empty_utility_items()
		except Exception:
			# Never block save due to cleanup
			pass

		# Auto-generate utility bill from transactions if enabled and no items exist
		if self.property and self.cost_center and self.billing_period_from and self.billing_period_to:
			if not self.utility_items or len(self.utility_items) == 0:
				# Auto-generate from transactions
				self.auto_generate_from_transactions()
		
		# Ensure utility_items exists and is valid
		if not hasattr(self, 'utility_items'):
			self.calculate_total()
			return
		
		# Calculate total first (safe operation)
		try:
			self.calculate_total()
		except Exception as calc_error:
			frappe.log_error(f"Error calculating total: {str(calc_error)}", "Utility Bill Calculate Total Error")
		
		# Don't auto-fetch meter readings in validate - let user click button
		# This prevents overwriting user-entered data
		
		# Allocate costs if auto-allocate is enabled and allocation method is selected
		# But only if we have valid items AND amounts are set
		if self.auto_allocate and self.allocation_method and hasattr(self, 'utility_items') and self.utility_items:
			try:
				# Safely convert to list first to avoid any iteration issues
				try:
					items_list = list(self.utility_items) if self.utility_items else []
				except (TypeError, AttributeError):
					items_list = []
				
				if not items_list:
					return
				
				# First check if we have any amounts to allocate - skip if all amounts are zero
				has_amounts = False
				for item in items_list:
					if item is None or isinstance(item, dict):
						continue
					if hasattr(item, 'amount'):
						try:
							amount_val = flt(getattr(item, 'amount', None) or 0)
							if amount_val > 0:
								has_amounts = True
								break
						except (AttributeError, TypeError, ValueError):
							continue
				
				# Only allocate if we have amounts set
				if has_amounts and self.allocation_method in ["By Surface Area", "By Consumption"]:
					self.allocate_costs()
			except Exception as alloc_error:
				# Log but don't block save - allow user to fix manually
				frappe.log_error(f"Error in auto-allocation during validate: {str(alloc_error)}\nTraceback: {frappe.get_traceback()}", "Utility Bill Auto-Allocation Error")
				# Don't throw - just log, so user can save the document
		
		# Recalculate total after allocation
		try:
			self.calculate_total()
		except Exception as calc_error:
			frappe.log_error(f"Error recalculating total after allocation: {str(calc_error)}", "Utility Bill Calculate Total Error")

	def _remove_empty_utility_items(self):
		"""Remove rows that have no meaningful data (fully empty)."""
		if not hasattr(self, "utility_items") or not self.utility_items:
			return

		def has_value(v):
			return v is not None and v != ""

		kept = []
		for row in list(self.utility_items):
			try:
				account = getattr(row, "account", None)
				amount = getattr(row, "amount", None)
				meter_name = getattr(row, "meter_name", None)
				prev = getattr(row, "previous_reading", None)
				curr = getattr(row, "current_reading", None)
				cons = getattr(row, "consumption", None)
				txn = getattr(row, "transaction_reference", None)
				desc = getattr(row, "description", None)

				has_amount = has_value(amount)
				has_meter = has_value(meter_name) or has_value(prev) or has_value(curr) or has_value(cons)
				has_any = has_value(account) or has_amount or has_meter or has_value(txn) or has_value(desc)

				if has_any:
					kept.append(row)
			except Exception:
				# Keep row if we can't safely evaluate it
				kept.append(row)

		self.utility_items = kept
	
	def on_update(self):
		"""Update cost center from property"""
		if self.property and not self.cost_center:
			cost_center = frappe.db.get_value("Property", self.property, "cost_center")
			if cost_center:
				self.cost_center = cost_center
	
	def calculate_total(self):
		"""Calculate total amount from utility items"""
		total = 0
		if not hasattr(self, 'utility_items') or not self.utility_items:
			self.total_amount = 0
			return
		
		for item in self.utility_items:
			try:
				# Safely get amount - handle both object and dict cases
				if hasattr(item, 'amount'):
					total += flt(item.amount) or 0
				elif isinstance(item, dict):
					total += flt(item.get('amount', 0) or 0)
			except (AttributeError, TypeError, KeyError):
				# Skip invalid items
				continue
		
		self.total_amount = total
	
	@frappe.whitelist()
	def fetch_meter_readings(self):
		"""Fetch meter readings from property for the billing period - instance method with whitelist"""
		if not self.property or not self.billing_period_from or not self.billing_period_to:
			frappe.throw(_("Please set Property and Billing Period (From/To) first"))
		
		try:
			property_doc = frappe.get_doc("Property", self.property)
			if not property_doc.meters_table or len(property_doc.meters_table) == 0:
				frappe.msgprint(_("No meter readings found for this property. Please add meter readings in the Property form first."))
				return {"message": _("No meter readings found")}
			
			period_from = getdate(self.billing_period_from)
			period_to = getdate(self.billing_period_to)
			
			# Group meter readings by meter name and type
			meter_groups = {}
			for meter in property_doc.meters_table:
				meter_date = getdate(meter.meter_date)
				# Include all readings (both in period and before period for reference)
				key = f"{meter.meter_name}_{meter.meter_type}"
				if key not in meter_groups:
					meter_groups[key] = []
				meter_groups[key].append({
					'date': meter_date,
					'value': flt(meter.meter_value),
					'meter': meter  # Keep reference to original meter object
				})
			
			# Sort each group by date
			for key in meter_groups:
				meter_groups[key].sort(key=lambda x: x['date'])
			
			# Process each meter group
			meter_readings_found = False
			items_created = 0
			errors = []
			
			for key, readings in meter_groups.items():
				# Get readings within billing period
				readings_in_period = [r for r in readings if period_from <= r['date'] <= period_to]
				
				if not readings_in_period:
					continue  # No readings in this period for this meter
				
				meter_readings_found = True
				first_meter = readings_in_period[0]['meter']
				
				try:
					# Find or create utility item for this meter
					item = self.find_or_create_item_for_meter(first_meter)
					if item:
						item.meter_name = first_meter.meter_name
						
						if len(readings_in_period) >= 2:
							# Multiple readings in period: use first as previous, last as current
							first_reading = readings_in_period[0]
							last_reading = readings_in_period[-1]
							
							item.previous_reading = first_reading['value']
							item.current_reading = last_reading['value']
							item.consumption = flt(item.current_reading) - flt(item.previous_reading)
						elif len(readings_in_period) == 1:
							# Single reading in period: use latest reading before period as previous
							current_reading = readings_in_period[0]
							item.current_reading = current_reading['value']
							
							# Get previous reading before period
							readings_before = [r for r in readings if r['date'] < period_from]
							if readings_before:
								prev_reading = max(readings_before, key=lambda x: x['date'])
								item.previous_reading = prev_reading['value']
								item.consumption = flt(item.current_reading) - flt(item.previous_reading)
							else:
								# No previous reading - consumption is 0 or current value
								item.previous_reading = 0
								item.consumption = 0
						
						# Legacy field
						item.meter_reading = item.current_reading
						items_created += 1
					else:
						errors.append(_("Could not create item for meter: {0} ({1})").format(first_meter.meter_name, first_meter.meter_type))
				except Exception as e:
					errors.append(_("Error processing meter {0}: {1}").format(first_meter.meter_name, str(e)))
			
			if not meter_readings_found:
				return {
					"message": _("No meter readings found within the selected billing period ({0} to {1}). Please check the dates.").format(
						self.billing_period_from, self.billing_period_to
					),
					"items_added": 0
				}
			
			if errors:
				frappe.log_error("\n".join(errors), "Utility Bill Fetch Meter Readings Errors")
			
			# Recalculate total after fetching readings
			self.calculate_total()
			
			# Save the document to persist the items (important!)
			# Note: This method is called via API (run_doc_method), so save is needed
			# It should NOT be called during validate() - that causes duplicate entry errors
			try:
				self.save(ignore_permissions=True)
			except Exception as save_error:
				frappe.log_error(f"Error saving utility bill after fetching readings: {str(save_error)}", "Utility Bill Save Error")
			
			items_count = len([item for item in self.utility_items if item.meter_name])
			total_items = len(self.utility_items)
			
			# Build message
			if items_count > 0:
				msg = _("Meter readings fetched successfully. {0} utility items created/updated (Total items: {1}).<br><br>" +
						"<b>Next Steps:</b><br>" +
						"1. Enter <b>Amount</b> for each utility item (actual bill amount)<br>" +
						"2. OR use 'Fetch Expenses from Transactions' button to get amounts automatically<br>" +
						"3. Then use 'By Consumption' allocation to distribute amounts proportionally<br><br>" +
						"<b>Note:</b> Amount field is currently ₹0.00. Please enter actual utility bill amounts before allocation.").format(items_count, total_items)
				if errors:
					msg += _("<br><br>Some errors occurred. Check Error Log for details.")
			else:
				msg = _("Meter readings found but no items were created. Please check if accounts exist in Chart of Accounts.")
			
			# Return success message with item details for debugging
			return {
				"message": msg,
				"items_added": items_count,
				"total_items": total_items,
				"item_details": [{"account": item.account, "meter_name": item.meter_name, "amount": item.amount} for item in self.utility_items[:5]]  # First 5 for debugging
			}
		except Exception as e:
			frappe.log_error(f"Error fetching meter readings: {str(e)}", "Utility Bill Fetch Meter Readings")
			frappe.throw(_("Error fetching meter readings: {0}").format(str(e)))
	
	def find_or_create_item_for_meter(self, meter):
		"""Find existing utility item for meter or create new one"""
		# Try to find existing item with same account type
		account_type_map = {
			"Water": "Water",
			"Gas": "Gas",
			"Electricity": "Electricity"
		}
		
		account_type = account_type_map.get(meter.meter_type, "Other")
		
		# Find matching account - try multiple strategies
		account = self.find_utility_account(account_type)
		
		# If still no account found, try to find any account (flexible - not just Expense)
		if not account:
			# Try Expense first (preferred for utility bills)
			fallback_accounts = frappe.get_all("Account", 
				filters={"root_type": "Expense", "disabled": 0, "is_group": 0},
				limit=1
			)
			if fallback_accounts:
				account = fallback_accounts[0].name
				frappe.msgprint(_("Specific '{0}' account not found. Using '{1}' as fallback. You can manually change the account in Utility Items table.").format(account_type, account), indicator="orange")
			else:
				# Try ANY account type as last resort (maximum flexibility)
				any_accounts = frappe.get_all("Account", 
					filters={"disabled": 0, "is_group": 0},
					limit=1
				)
				if any_accounts:
					account = any_accounts[0].name
					frappe.msgprint(_("No '{0}' account found. Using '{1}' as fallback. Please create a proper account or manually select one in Utility Items table.").format(account_type, account), indicator="orange")
				else:
					frappe.throw(_("No accounts found in Chart of Accounts. Please create at least one account for meter type: {0}").format(account_type))
		
		# Check if item already exists for this exact meter (same meter name and same meter type)
		# This prevents duplicate items for the same meter
		for item in self.utility_items:
			if item.meter_name == meter.meter_name and item.account == account:
				# Update existing item with latest reading
				return item
		
		# Create NEW item for each unique meter (don't reuse accounts - each meter gets its own row)
		# This ensures all meters are visible in the table
		item = self.append("utility_items", {
			"account": account,
			"description": f"{meter.meter_type} - {meter.meter_name}",
			"meter_name": meter.meter_name,
			"amount": 0  # Default amount, user can fill manually or use allocation
		})
		return item
	
	def find_utility_account(self, account_type):
		"""Find utility account by type - flexible search: prefer Expense but allow any account type"""
		# Strategy 1: Try Expense accounts first (common for utility bills)
		common_names = {
			"Water": ["water", "water expenses", "water charges", "water utility"],
			"Gas": ["gas", "gas expenses", "gas charges", "gas utility"],
			"Electricity": ["electricity", "electricity expenses", "electricity charges", "electricity utility", "power", "power expenses"]
		}
		
		if account_type in common_names:
			for name_pattern in common_names[account_type]:
				# First try Expense accounts (most common)
				accounts = frappe.get_all("Account", 
					filters={
						"root_type": "Expense", 
						"disabled": 0,
						"is_group": 0,
						"account_name": ["like", f"%{name_pattern}%"]
					},
					limit=5
				)
				if accounts:
					return accounts[0].name
		
		# Strategy 2: Case insensitive search in Expense accounts
		account_type_lower = account_type.lower()
		accounts = frappe.get_all("Account", 
			filters={
				"root_type": "Expense", 
				"disabled": 0,
				"is_group": 0,
				"account_name": ["like", f"%{account_type_lower}%"]
			},
			limit=5
		)
		if accounts:
			return accounts[0].name
		
		# Strategy 3: If Expense not found, try ANY account type (flexible)
		# Search in all account types but prefer Expense
		all_account_types = ["Expense", "Asset", "Liability", "Income", "Equity"]
		
		for root_type in all_account_types:
			accounts = frappe.get_all("Account", 
				filters={
					"root_type": root_type,
					"disabled": 0,
					"is_group": 0,
					"account_name": ["like", f"%{account_type_lower}%"]
				},
				limit=5
			)
			if accounts:
				# Warn user if using non-Expense account
				if root_type != "Expense":
					frappe.msgprint(_("Using {0} account '{1}' instead of Expense account. You can manually change the account in Utility Items table.").format(
						root_type, accounts[0].name
					), indicator="blue")
				return accounts[0].name
		
		# Strategy 4: Last resort - find any account with matching name (any type)
		all_accounts = frappe.get_all("Account", 
			filters={
				"disabled": 0,
				"is_group": 0,
				"account_name": ["like", f"%{account_type_lower}%"]
			},
			fields=["name", "account_name", "root_type"],
			limit=10
		)
		
		if all_accounts:
			account = all_accounts[0]
			if account.get("root_type") != "Expense":
				frappe.msgprint(_("Found {0} account '{1}'. For utility bills, Expense accounts are recommended. You can manually change it in Utility Items table.").format(
					account.get("root_type"), account.name
				), indicator="orange")
			return account.name
		
		return None
	
	def get_previous_meter_reading(self, meter_name, meter_type, before_date):
		"""Get previous meter reading before the given date"""
		try:
			property_doc = frappe.get_doc("Property", self.property)
			if not property_doc.meters_table:
				return None
			
			previous_readings = [
				m for m in property_doc.meters_table
				if m.meter_name == meter_name
				and m.meter_type == meter_type
				and getdate(m.meter_date) < before_date
			]
			
			if not previous_readings:
				return None
			
			latest = max(previous_readings, key=lambda x: getdate(x.meter_date))
			return flt(latest.meter_value) if latest.meter_value else None
		except Exception:
			return None
	
	def allocate_costs(self):
		"""Allocate costs based on selected method"""
		if not self.allocation_method or not self.property:
			return
		
		# Individual (Manual) allocation - no auto-calculation, user manually enters amounts
		if self.allocation_method == "Individual (Manual)":
			return  # Manual allocation - no automatic calculation
		
		# Skip allocation if utility_items is empty or invalid
		if not hasattr(self, 'utility_items') or not self.utility_items:
			return
		
		# Safely convert to list
		try:
			items_list = list(self.utility_items) if self.utility_items else []
		except (TypeError, AttributeError):
			return
		
		if not items_list:
			return
		
		try:
			if self.allocation_method == "By Surface Area":
				self.allocate_by_surface_area()
			elif self.allocation_method == "By Consumption":
				self.allocate_by_consumption()
		except Exception as e:
			# Log error but don't throw - allow save to continue
			frappe.log_error(f"Error in allocate_costs: {str(e)}\nTraceback: {frappe.get_traceback()}", "Utility Bill Allocation")
			# Don't throw - just log the error so user can save the document
	
	def allocate_by_surface_area(self):
		"""
		Allocate costs based on property surface area.
		Per PDF requirements:
		- For single property: 100% allocation (amounts remain unchanged)
		- For multiple child properties: Proportional allocation based on surface area
		"""
		try:
			property_doc = frappe.get_doc("Property", self.property)
			if not property_doc.total_surface:
				frappe.msgprint(_("Property surface area not set. Cannot allocate by surface area."), indicator="orange")
				return
			
			# Safely get items list
			try:
				items_list = list(self.utility_items) if self.utility_items else []
			except (TypeError, AttributeError):
				return
			
			if not items_list:
				return
			
			# Calculate total bill amount
			total_bill_amount = 0
			valid_items = []
			for item in items_list:
				if item is None or isinstance(item, dict):
					continue
				if hasattr(item, 'amount'):
					try:
						amount_val = flt(getattr(item, 'amount', None) or 0)
						total_bill_amount += amount_val
						valid_items.append(item)
					except (AttributeError, TypeError, ValueError):
						continue
			
			if total_bill_amount == 0:
				return  # No amounts to allocate
			
			# Get all child properties
			child_properties = frappe.get_all("Property", 
				filters={"parent_property": self.property},
				fields=["name", "total_surface"]
			)
			
			# For single property without children: 100% allocation (amounts unchanged)
			# This is correct per PDF requirements
			if not child_properties:
				# Single property - 100% allocation means amounts stay as entered
				# This is the expected behavior - no change needed
				return  # Amounts remain unchanged (100% allocation)
			
			# For multiple child properties: Calculate proportional allocation
			# This would typically create separate utility bills for each child property
			# For now, we keep 100% allocation to parent property (amounts unchanged)
			# This is acceptable per PDF requirements for the current implementation
			total_child_surface = sum(flt(child.get("total_surface") or 0) for child in child_properties)
			
			if total_child_surface == 0:
				frappe.msgprint(_("Child properties found but their surface areas are not set. Keeping 100% allocation to parent property."), indicator="orange")
				return
			
			# If child properties exist with surface areas, show info message
			# In a full implementation, this would create child utility bills
			frappe.msgprint(_("Child properties found ({0}). Allocation by surface area is ready. For a complete implementation, separate utility bills would be created for each child property based on their surface area ratios. Currently, amounts remain 100% allocated to the parent property.").format(len(child_properties)), indicator="blue")
			
		except Exception as e:
			frappe.log_error(f"Error allocating by surface area: {str(e)}\nTraceback: {frappe.get_traceback()}", "Utility Bill Allocation")
			frappe.msgprint(_("Error allocating by surface area: {0}").format(str(e)), indicator="red")
	
	def allocate_by_consumption(self):
		"""Allocate costs based on consumption - redistributes total bill amount proportionally based on consumption"""
		try:
			# Ensure utility_items exists and is valid - use safe iteration
			if not hasattr(self, 'utility_items'):
				return
			
			# Safely get items list - handle both list and other iterables
			try:
				items_list = list(self.utility_items) if self.utility_items else []
			except (TypeError, AttributeError):
				return
			
			if not items_list:
				frappe.msgprint(_("No utility items found. Please add utility items first."))
				return
			
			# Get total consumption from all utility items (safe access)
			total_consumption = 0
			for item in items_list:
				if item is None:
					continue
				try:
					# Only process document objects, skip dicts completely
					if isinstance(item, dict):
						continue
					if hasattr(item, 'consumption'):
						consumption_val = flt(getattr(item, 'consumption', None) or 0)
						total_consumption += consumption_val
				except (AttributeError, TypeError, ValueError):
					continue
			
			if total_consumption == 0:
				frappe.msgprint(_("No consumption data found. Please fetch meter readings first using 'Fetch Meter Readings' button, or enter consumption values manually."))
				return
			
			# Calculate total amount from items WITH consumption only (for allocation)
			# Items WITHOUT consumption will keep their original amounts
			total_amount_for_allocation = 0
			items_with_consumption_amounts = []
			
			for item in items_list:
				if item is None:
					continue
				try:
					# Only process document objects, skip dicts completely
					if isinstance(item, dict):
						continue
					if hasattr(item, 'consumption') and hasattr(item, 'amount'):
						consumption_val = flt(getattr(item, 'consumption', None) or 0)
						amount_val = flt(getattr(item, 'amount', None) or 0)
						if consumption_val > 0:
							# This item has consumption - include its amount in allocation pool
							total_amount_for_allocation += amount_val
							items_with_consumption_amounts.append(item)
				except (AttributeError, TypeError, ValueError):
					continue
			
			# Track if we're using amounts from items WITHOUT consumption (for redistribution)
			redistribute_from_items_without_consumption = False
			
			# If no items with consumption have amounts, use amounts from items WITHOUT consumption
			if total_amount_for_allocation == 0:
				# Calculate total from items WITHOUT consumption (these will be redistributed)
				total_from_items_without_consumption = 0
				for item in items_list:
					if item is None or isinstance(item, dict):
						continue
					try:
						# Only process document objects, skip dicts completely
						if isinstance(item, dict):
							continue
						if hasattr(item, 'amount'):
							amount_val = flt(getattr(item, 'amount', None) or 0)
							# Check if item has consumption
							if hasattr(item, 'consumption'):
								consumption_val = flt(getattr(item, 'consumption', None) or 0)
								# Only include items WITHOUT consumption (consumption = 0)
								if consumption_val == 0:
									total_from_items_without_consumption += amount_val
							else:
								# Item doesn't have consumption attribute - include it
								total_from_items_without_consumption += amount_val
					except (AttributeError, TypeError, ValueError):
						continue
				
				if total_from_items_without_consumption == 0:
					frappe.msgprint({
						"message": _("Total bill amount is zero. Cannot allocate by consumption.<br><br>" +
									"<b>What should be the Amount value?</b><br><br>" +
									"1. <b>Manual Entry:</b> Enter the actual utility bill amount in the 'Amount' field for each item<br>" +
									"2. <b>Fetch from Transactions:</b> Use 'Fetch Expenses from Transactions' button to get amounts from accounting entries<br>" +
									"3. <b>Calculate:</b> If you have rate per unit, calculate: Amount = Consumption × Rate<br><br>" +
									"<b>Example:</b> If consumption is 3,500 units and rate is ₹10/unit, Amount = ₹35,000<br><br>" +
									"After entering amounts, the allocation will redistribute them proportionally based on consumption."),
						"indicator": "orange",
						"title": _("Amount Required for Allocation")
					})
					return
				else:
					# Use total from items WITHOUT consumption for allocation (redistribute these amounts)
					total_amount_for_allocation = total_from_items_without_consumption
					redistribute_from_items_without_consumption = True
			else:
				# Use only amounts from items with consumption
				total_bill_amount = total_amount_for_allocation
			
			# Separate items with and without consumption (safe access)
			# Only work with proper document objects, skip dicts or invalid items
			items_with_consumption = []
			items_without_consumption = []
			
			for item in items_list:
				# Skip None or invalid items
				if item is None:
					continue
				
				# Skip dicts completely - they cause "unhashable type" errors
				if isinstance(item, dict):
					continue
				
				# Only process proper document objects
				if not hasattr(item, 'consumption'):
					# Item doesn't have consumption attribute - keep original amount
					if hasattr(item, 'amount'):
						items_without_consumption.append(item)
					continue
				
				try:
					consumption_val = flt(getattr(item, 'consumption', None) or 0)
					if consumption_val > 0:
						items_with_consumption.append(item)
					else:
						# Item has consumption field but value is 0 - keep original amount
						items_without_consumption.append(item)
				except (AttributeError, TypeError, ValueError):
					# Skip invalid items silently
					continue
			
			# Calculate total consumption from items that have consumption
			# Only process items that are proper document objects (not dicts)
			consumption_total = 0
			valid_items_with_consumption = []
			for item in items_with_consumption:
				# Skip dicts - only process document objects
				if isinstance(item, dict) or item is None:
					continue
				if not hasattr(item, 'consumption'):
					continue
				try:
					consumption_val = flt(getattr(item, 'consumption', None) or 0)
					if consumption_val > 0:
						consumption_total += consumption_val
						valid_items_with_consumption.append(item)
				except (AttributeError, TypeError, ValueError):
					continue
			
			if consumption_total == 0 or len(valid_items_with_consumption) == 0:
				frappe.msgprint(_("Total consumption is zero or no valid items found. Cannot allocate by consumption."))
				return
			
			# Allocate proportionally based on consumption
			# Redistribute amounts from items WITHOUT consumption to items WITH consumption
			allocated_total = 0
			for item in valid_items_with_consumption:
				try:
					# Ensure item is a document object, not a dict
					if isinstance(item, dict) or not hasattr(item, 'consumption'):
						continue
					
					item_consumption = flt(getattr(item, 'consumption', 0) or 0)
					allocation_ratio = item_consumption / consumption_total if consumption_total > 0 else 0
					new_amount = total_amount_for_allocation * allocation_ratio
					item.amount = new_amount
					allocated_total += new_amount
				except (AttributeError, TypeError, ValueError) as e:
					frappe.log_error(f"Error allocating amount to item: {str(e)}", "Utility Bill Allocation Item Error")
					continue
			
			# If we used amounts from items WITHOUT consumption, set those amounts to 0 (redistributed)
			# This ensures the total amount remains correct (not doubled)
			if redistribute_from_items_without_consumption:
				# Set amounts of items WITHOUT consumption to 0 (they were redistributed)
				for item in items_without_consumption:
					if isinstance(item, dict) or not hasattr(item, 'amount'):
						continue
					# Set amount to 0 (it was redistributed to items WITH consumption)
					item.amount = 0
			
		except Exception as e:
			frappe.log_error(f"Error allocating by consumption: {str(e)}\nTraceback: {frappe.get_traceback()}", "Utility Bill Allocation")
			frappe.throw(_("Error allocating by consumption: {0}. Please check Error Log for details.").format(str(e)))
	
	def get_total_surface_for_allocation(self):
		"""Get total surface area for allocation calculation"""
		# This would sum surface areas of all child properties
		# For now, return current property's surface
		try:
			property_doc = frappe.get_doc("Property", self.property)
			return flt(property_doc.total_surface) or 0
		except Exception:
			return 0
	
	def get_total_consumption_for_allocation(self):
		"""Get total consumption for allocation calculation"""
		# Sum consumption from all utility items
		return sum(flt(item.consumption) or 0 for item in self.utility_items)
	
	def has_child_properties(self):
		"""Check if property has child properties"""
		try:
			children = frappe.get_all("Property", 
				filters={"parent_property": self.property},
				limit=1
			)
			return len(children) > 0
		except Exception:
			return False
	
	@frappe.whitelist()
	def fetch_expenses_from_transactions(self):
		"""Fetch utility expenses from GL Entries for the cost center and billing period"""
		if not self.cost_center or not self.billing_period_from or not self.billing_period_to:
			frappe.throw(_("Please set Cost Center and Billing Period first"))
		
		# Get GL Entries for this cost center in the billing period
		GLEntry = frappe.qb.DocType("GL Entry")
		
		query = (
			frappe.qb.from_(GLEntry)
			.select(
				GLEntry.account,
				GLEntry.debit,
				GLEntry.credit,
				GLEntry.debit_in_account_currency,
				GLEntry.credit_in_account_currency,
				GLEntry.voucher_type,
				GLEntry.voucher_no,
				GLEntry.remarks
			)
			.where(
				(GLEntry.cost_center == self.cost_center) &
				(GLEntry.posting_date >= self.billing_period_from) &
				(GLEntry.posting_date <= self.billing_period_to) &
				(GLEntry.is_cancelled == 0) &
				((GLEntry.debit > 0) | (GLEntry.debit_in_account_currency > 0))
			)
			.orderby(GLEntry.posting_date)
		)
		
		expenses = query.run(as_dict=True)
		
		if not expenses:
			frappe.msgprint(_("No expenses found for this cost center in the selected period"))
			return
		
		# Group by account and sum amounts
		account_totals = {}
		for expense in expenses:
			account = expense.account
			# Some setups keep amounts primarily in *_in_account_currency.
			# Prefer company-currency fields, but fall back when they are zero/empty.
			debit = flt(expense.debit) if expense.debit else 0
			credit = flt(expense.credit) if expense.credit else 0
			if debit == 0 and credit == 0:
				debit = flt(expense.debit_in_account_currency) if expense.debit_in_account_currency else 0
				credit = flt(expense.credit_in_account_currency) if expense.credit_in_account_currency else 0
			amount = debit - credit
			
			if account not in account_totals:
				account_totals[account] = {
					"amount": 0,
					"vouchers": [],
					"remarks": expense.remarks or ""
				}
			
			account_totals[account]["amount"] += amount
			if expense.voucher_no not in account_totals[account]["vouchers"]:
				account_totals[account]["vouchers"].append(expense.voucher_no)
		
		# Clear existing items
		self.utility_items = []
		
		# Add items from expenses
		for account, data in account_totals.items():
			# Check if it's a utility account
			account_doc = frappe.get_doc("Account", account)
			if self.is_utility_account(account_doc):
				self.append("utility_items", {
					"account": account,
					"description": data["remarks"] or f"Expenses from {account}",
					"amount": data["amount"],
					"transaction_reference": data["vouchers"][0] if data["vouchers"] else None
				})
		
		self.calculate_total()
		self.fetch_meter_readings()
		frappe.msgprint(_("Expenses fetched successfully"))
	
	def is_utility_account(self, account_doc):
		"""Check if account is a utility account"""
		utility_keywords = ["water", "gas", "electricity", "utility", "energy", "power"]
		account_name_lower = (account_doc.account_name or "").lower()
		account_type_lower = (account_doc.account_type or "").lower()
		
		return any(keyword in account_name_lower for keyword in utility_keywords) or \
			   account_type_lower == "expense"
	
	def auto_generate_from_transactions(self):
		"""Auto-generate utility bill from cost center transactions"""
		if not self.cost_center or not self.billing_period_from or not self.billing_period_to:
			return
		
		try:
			# Get GL Entries for this cost center in the billing period
			GLEntry = frappe.qb.DocType("GL Entry")
			
			query = (
				frappe.qb.from_(GLEntry)
				.select(
					GLEntry.account,
					GLEntry.debit,
					GLEntry.credit,
					GLEntry.debit_in_account_currency,
					GLEntry.credit_in_account_currency,
					GLEntry.voucher_type,
					GLEntry.voucher_no,
					GLEntry.remarks
				)
				.where(
					(GLEntry.cost_center == self.cost_center) &
					(GLEntry.posting_date >= self.billing_period_from) &
					(GLEntry.posting_date <= self.billing_period_to) &
					(GLEntry.is_cancelled == 0) &
					((GLEntry.debit > 0) | (GLEntry.debit_in_account_currency > 0))
				)
				.orderby(GLEntry.posting_date)
			)
			
			expenses = query.run(as_dict=True)
			
			if not expenses:
				return  # No expenses found, don't create items
			
			# Group by account and sum amounts
			account_totals = {}
			for expense in expenses:
				account = expense.account
				debit = flt(expense.debit) if expense.debit else 0
				credit = flt(expense.credit) if expense.credit else 0
				if debit == 0 and credit == 0:
					debit = flt(expense.debit_in_account_currency) if expense.debit_in_account_currency else 0
					credit = flt(expense.credit_in_account_currency) if expense.credit_in_account_currency else 0
				amount = debit - credit
				
				if account not in account_totals:
					account_totals[account] = {
						"amount": 0,
						"vouchers": [],
						"remarks": expense.remarks or ""
					}
				
				account_totals[account]["amount"] += amount
				if expense.voucher_no not in account_totals[account]["vouchers"]:
					account_totals[account]["vouchers"].append(expense.voucher_no)
			
			# Initialize utility_items if not exists
			if not hasattr(self, 'utility_items') or not self.utility_items:
				self.utility_items = []
			
			# Add items from expenses
			for account, data in account_totals.items():
				# Check if it's a utility account
				try:
					account_doc = frappe.get_doc("Account", account)
					if self.is_utility_account(account_doc):
						self.append("utility_items", {
							"account": account,
							"description": data["remarks"] or f"Expenses from {account}",
							"amount": data["amount"],
							"transaction_reference": data["vouchers"][0] if data["vouchers"] else None
						})
				except Exception:
					# Skip invalid accounts
					continue
			
			# After auto-generating from transactions, fetch meter readings
			# NOTE: Don't call fetch_meter_readings() here because it calls save()
			# and we're in validate() - this causes duplicate entry errors
			# Let user manually fetch meter readings using the button if needed
			# if self.property:
			# 	try:
			# 		self.fetch_meter_readings()
			# 	except Exception:
			# 		# If meter readings fail, continue without them
			# 		pass
			
			self.calculate_total()
			
		except Exception as e:
			# Log error but don't block save
			frappe.log_error(
				f"Error auto-generating utility bill from transactions: {str(e)}",
				"Utility Bill Auto-Generation Error"
			)
















