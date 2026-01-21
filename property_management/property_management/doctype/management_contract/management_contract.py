# Copyright (c) 2026, property_management and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate


class ManagementContract(Document):
	def validate(self):
		if self.start_date and self.end_date and getdate(self.end_date) < getdate(self.start_date):
			frappe.throw(_("End Date must be after Start Date"))

		# Default status behavior
		if self.docstatus == 0 and not self.status:
			self.status = "Draft"

		# Basic validation for rules
		for r in self.fee_rules or []:
			if not getattr(r, "enabled", 1):
				continue
			if not r.fee_type:
				frappe.throw(_("Fee Type is required in Fee Rules"))

	def on_submit(self):
		# On submit, move to Active unless user explicitly set something else
		if self.status in ("Draft", ""):
			self.status = "Active"
			self.db_set("status", "Active")

	def on_cancel(self):
		self.db_set("status", "Cancelled")

