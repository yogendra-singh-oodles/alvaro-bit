# Copyright (c) 2024, property_management and contributors
# For license information, please see license.txt

"""
Setup utilities for Property Management module
These functions can be called manually or automatically during installation
"""

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_field


@frappe.whitelist()
def setup_google_places_field():
	"""
	Manually setup Google Places API Key field in System Settings.
	This is called automatically during installation, but can also be called manually.
	"""
	try:
		# Check if field already exists
		if frappe.db.exists("Custom Field", {
			"dt": "System Settings",
			"fieldname": "google_places_api_key"
		}):
			return {
				"status": "success",
				"message": _("Google Places API Key field already exists in System Settings."),
				"field_exists": True
			}
		
		# Create custom field in System Settings
		custom_field = frappe.get_doc({
			"doctype": "Custom Field",
			"dt": "System Settings",
			"fieldname": "google_places_api_key",
			"label": "Google Places API Key",
			"fieldtype": "Data",
			"insert_after": "enable_password_policy",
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
		
		# Clear cache to refresh System Settings
		frappe.clear_cache(doctype="System Settings")
		
		return {
			"status": "success",
			"message": _("Google Places API Key field has been successfully added to System Settings. Please refresh the page and add your API key."),
			"field_exists": True
		}
		
	except Exception as e:
		frappe.log_error(
			f"Error creating Google Places API Key field: {str(e)}",
			"Google Places Field Setup Error"
		)
		return {
			"status": "error",
			"message": _("Error creating field: {0}").format(str(e)),
			"field_exists": False
		}

