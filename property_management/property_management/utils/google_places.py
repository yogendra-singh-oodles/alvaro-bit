# Copyright (c) 2024, property_management and contributors
# For license information, please see license.txt

"""
Google Places API Integration Utilities

This module provides utilities for Google Places API integration.
The API key should be configured in System Settings.
"""

import frappe
from frappe import _


@frappe.whitelist()
def get_google_places_api_key():
	"""
	Get Google Places API key from System Settings.
	Returns None if not configured.
	Automatically creates field if it doesn't exist (for existing installations).
	"""
	try:
		# First check if field exists in meta
		system_settings_meta = frappe.get_meta("System Settings")
		field_exists = any(field.fieldname == "google_places_api_key" for field in system_settings_meta.fields)
		
		if not field_exists:
			# Field doesn't exist - try to create it automatically
			try:
				from property_management.property_management.utils.setup import setup_google_places_field
				result = setup_google_places_field()
				if result.get("status") == "success":
					# Field created, reload meta and try again
					frappe.clear_cache(doctype="System Settings")
					system_settings_meta = frappe.get_meta("System Settings")
					field_exists = any(field.fieldname == "google_places_api_key" for field in system_settings_meta.fields)
			except Exception as setup_error:
				# Setup failed - return None gracefully
				frappe.log_error(f"Error auto-creating Google Places field: {str(setup_error)}", "Google Places Auto-Setup Error")
				return {"api_key": None, "field_exists": False, "auto_created": False}
		
		if not field_exists:
			# Still doesn't exist after trying to create
			return {"api_key": None, "field_exists": False, "auto_created": False}
		
		# Field exists - get value
		api_key = frappe.db.get_single_value("System Settings", "google_places_api_key")
		return {
			"api_key": api_key, 
			"field_exists": True,
			"auto_created": False
		} if api_key else {
			"api_key": None, 
			"field_exists": True,
			"auto_created": False
		}
	except Exception as e:
		# Field doesn't exist or error - return None gracefully
		frappe.log_error(f"Error getting Google Places API key: {str(e)}", "Google Places API Key Error")
		return {"api_key": None, "field_exists": False, "auto_created": False}


@frappe.whitelist()
def get_place_details(place_id):
	"""
	Get place details from Google Places API using place_id.
	This requires Google Places API to be configured.
	"""
	try:
		import requests
		
		api_key = frappe.db.get_single_value("System Settings", "google_places_api_key")
		if not api_key:
			frappe.throw(_("Google Places API key not configured in System Settings"))
		
		url = f"https://maps.googleapis.com/maps/api/place/details/json"
		params = {
			"place_id": place_id,
			"key": api_key,
			"fields": "formatted_address,address_components,geometry"
		}
		
		response = requests.get(url, params=params)
		data = response.json()
		
		if data.get("status") == "OK":
			return data.get("result")
		else:
			frappe.throw(_("Error fetching place details: {0}").format(data.get("status")))
			
	except ImportError:
		frappe.throw(_("requests library not installed. Please install it: pip install requests"))
	except Exception as e:
		frappe.log_error(f"Error fetching Google Places details: {str(e)}", "Google Places API Error")
		frappe.throw(_("Error fetching place details. Check Error Log for details."))


