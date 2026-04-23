import frappe
from frappe.model.document import Document


class ServiceFeedback(Document):
	def validate(self):
		if self.rating is None:
			return

		if self.rating < 1 or self.rating > 5:
			frappe.throw("Rating must be between 1 and 5.")
