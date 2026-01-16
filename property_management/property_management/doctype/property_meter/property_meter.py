# Copyright (c) 2024, property_management and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import flt, getdate


class PropertyMeter(Document):
	def validate(self):
		"""
		Calculate consumption for meter readings.

		Note: When this doctype is used as a child table inside `Property.meters_table`,
		the parent `Property.validate()` computes `previous_reading` and `consumption`
		(using all rows + DB history). In that case we must NOT overwrite those values
		here, otherwise consumption will always reset to 0.
		"""
		if getattr(self, "parenttype", None) == "Property" and getattr(self, "parentfield", None) == "meters_table":
			return

		self.calculate_consumption()
	
	def calculate_consumption(self):
		"""Calculate consumption = current reading - previous reading"""
		if self.meter_value is None:
			self.consumption = 0
			self.previous_reading = None
			return
		
		# Get previous reading for the same meter name and type
		previous_reading = self.get_previous_reading()
		self.previous_reading = previous_reading
		
		if previous_reading is not None:
			self.consumption = flt(self.meter_value) - flt(previous_reading)
		else:
			self.consumption = 0
	
	def get_previous_reading(self):
		"""Get the most recent previous reading for this meter
		Note: Consumption is now calculated in Property document's validate method
		This method is kept for backward compatibility but may not work in all cases"""
		# Consumption calculation is handled in Property.validate()
		# This method is called but the main calculation happens in parent
		return None














