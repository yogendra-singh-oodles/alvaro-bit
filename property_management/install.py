# Copyright (c) 2024, property_management and contributors
# For license information, please see license.txt

"""
Installation and setup functions for Property Management app
"""

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_field


def after_install():
	"""
	Run after app installation.
	Automatically creates custom fields and setup required configurations.
	"""
	setup_google_places_field()


def setup_google_places_field():
	"""
	Automatically create Google Places API Key field in System Settings.
	This field is created automatically - user doesn't need to add it manually.
	"""
	try:
		# Check if field already exists
		if frappe.db.exists("Custom Field", {
			"dt": "System Settings",
			"fieldname": "google_places_api_key"
		}):
			# Field already exists, skip
			return
		
		# Create custom field in System Settings
		custom_field = frappe.get_doc({
			"doctype": "Custom Field",
			"dt": "System Settings",
			"fieldname": "google_places_api_key",
			"label": "Google Places API Key",
			"fieldtype": "Data",
			"insert_after": "enable_password_policy",  # Insert after a common field
			"description": "Google Places API key for address autocomplete in Property forms. Get API key from Google Cloud Console.",
			"default": "",
			"reqd": 0,
			"hidden": 0,
			"read_only": 0,
			"is_system_generated": 1,
			"owner": "Administrator"
		})
		
		custom_field.insert(ignore_permissions=True)
		frappe.db.commit()
		
		# Don't show message during installation (silent setup)
		# Message will be shown only if called manually
		if frappe.flags.in_install:
			# Silent during installation
			pass
		else:
			frappe.msgprint(
				_("Google Places API Key field has been automatically added to System Settings."),
				indicator="green",
				title=_("Setup Complete")
			)
		
	except Exception as e:
		# Log error but don't break installation
		frappe.log_error(
			f"Error creating Google Places API Key field: {str(e)}",
			"Property Management Installation Error"
		)
		# Don't throw - allow installation to continue
		# Field can be added manually if needed


def before_uninstall():
	"""
	Run before app uninstallation.
	Clean up custom fields if needed.
	"""
	# Optionally remove custom field on uninstall
	# For now, we'll leave it (user might want to keep it)
	pass

