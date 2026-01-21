# Copyright (c) 2026, property_management and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class ManagementFeeEntry(Document):
	def validate(self):
		if self.fee_amount is None or flt(self.fee_amount) <= 0:
			frappe.throw(_("Fee Amount must be greater than 0"))

