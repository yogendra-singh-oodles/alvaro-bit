# Copyright (c) 2024, property_management and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import flt


class UtilityBillItem(Document):
	def validate(self):
		"""Calculate consumption from readings"""
		self.calculate_consumption()
	
	def calculate_consumption(self):
		"""Calculate consumption = current reading - previous reading"""
		if self.current_reading and self.previous_reading:
			self.consumption = flt(self.current_reading) - flt(self.previous_reading)
		elif self.current_reading:
			self.consumption = flt(self.current_reading)
		else:
			self.consumption = 0
		
		# Update legacy field
		if self.current_reading:
			self.meter_reading = self.current_reading












