import frappe


def execute():
	"""Migrate Property Owner Link fieldname from reserved `owner` to `property_owner`.

	Historically the child table `Property Owner Link` used a field called `owner`, which conflicts
	with Frappe's built-in `owner` column (document creator user). On save/submit, Frappe overwrites
	that column with the session user (e.g. Administrator), causing Property Owner links to change.

	After the model sync, the table has a new column `property_owner`. This patch copies legacy
	values from `owner` -> `property_owner` only when the value actually matches an existing
	`Property Owner` record, so we don't copy user IDs/emails.
	"""

	if not frappe.db.table_exists("Property Owner Link"):
		return

	# Ensure the new column exists (post_model_sync)
	cols = {c[0] for c in frappe.db.sql("SHOW COLUMNS FROM `tabProperty Owner Link`")}
	if "property_owner" not in cols:
		return

	# Copy only when owner value refers to a real Property Owner doc
	frappe.db.sql(
		"""
		UPDATE `tabProperty Owner Link` pol
		SET pol.property_owner = pol.owner
		WHERE (pol.property_owner IS NULL OR pol.property_owner = '')
		  AND pol.owner IS NOT NULL AND pol.owner != ''
		  AND EXISTS (SELECT 1 FROM `tabProperty Owner` po WHERE po.name = pol.owner)
		"""
	)

