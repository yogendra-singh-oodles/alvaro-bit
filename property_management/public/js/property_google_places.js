// Copyright (c) 2024, property_management and contributors
// For license information, please see license.txt

/**
 * Google Places API Integration for Property Address
 * 
 * This script adds Google Places autocomplete functionality to the address field.
 * Users need to configure Google Places API key in System Settings.
 */

frappe.provide('property_management');

property_management.init_google_places = function(frm) {
	// Check if Google Places API is enabled
	// Field will be auto-created if it doesn't exist
	frappe.call({
		method: 'property_management.property_management.utils.google_places.get_google_places_api_key',
		callback: function(r) {
			if (r.message && r.message.api_key) {
				load_google_places_script(r.message.api_key, frm);
			} else {
				// Field doesn't exist or API key not configured - graceful degradation
				if (r.message && !r.message.field_exists) {
					// Field doesn't exist - it will be auto-created on next call
					// For now, just log (no user action needed)
					console.log('Google Places API key field will be auto-created. Manual address entry available.');
				} else {
					// Field exists but API key not configured
					console.log('Google Places API key not configured. Address autocomplete disabled. Manual entry still available.');
					// Optional: Show info to admin users (only if field exists but key not set)
					if (r.message && r.message.field_exists && (frappe.user.has_role('System Manager') || frappe.user.has_role('Administrator'))) {
						frappe.show_alert({
							message: __('Google Places API key not configured. Add API key in System Settings for address autocomplete.'),
							indicator: 'blue'
						}, 5);
					}
				}
			}
		},
		error: function(r) {
			// Error getting API key - graceful degradation
			console.log('Error checking Google Places API key. Manual address entry available.');
		}
	});
};

function load_google_places_script(api_key, frm) {
	// Check if Google Places script is already loaded
	if (window.google && window.google.maps && window.google.maps.places) {
		init_autocomplete(frm, api_key);
		return;
	}
	
	// Load Google Places API script
	const script = document.createElement('script');
	script.src = `https://maps.googleapis.com/maps/api/js?key=${api_key}&libraries=places&callback=initGooglePlacesAutocomplete`;
	script.async = true;
	script.defer = true;
	
	// Store frm in global scope for callback
	window._property_management_frm = frm;
	
	window.initGooglePlacesAutocomplete = function() {
		init_autocomplete(window._property_management_frm, api_key);
	};
	
	document.head.appendChild(script);
}

function init_autocomplete(frm, api_key) {
	if (!frm || !frm.fields_dict || !frm.fields_dict.address) {
		return;
	}
	
	const address_field = frm.fields_dict.address;
	if (!address_field.$input || !address_field.$input.length) {
		return;
	}
	
	const address_input = address_field.$input[0];
	
	// Create autocomplete instance
	const autocomplete = new google.maps.places.Autocomplete(address_input, {
		types: ['address'],
		componentRestrictions: { country: [] } // Allow all countries
	});
	
	// When place is selected, fill in address fields
	autocomplete.addListener('place_changed', function() {
		const place = autocomplete.getPlace();
		
		if (!place.geometry) {
			frappe.msgprint({
				message: __('No details available for the selected place.'),
				indicator: 'orange',
				title: __('Place Details Not Available')
			});
			return;
		}
		
		// Extract address components
		let address_line_1 = '';
		let address_line_2 = '';
		let city = '';
		let state = '';
		let country = '';
		let pincode = '';
		let google_places_id = place.place_id;
		
		// Parse address components
		for (let component of place.address_components) {
			const component_type = component.types[0];
			
			switch (component_type) {
				case 'street_number':
					address_line_1 = component.long_name + ' ';
					break;
				case 'route':
					address_line_1 += component.long_name;
					break;
				case 'sublocality_level_1':
				case 'sublocality':
					if (!address_line_2) {
						address_line_2 = component.long_name;
					}
					break;
				case 'locality':
				case 'administrative_area_level_2':
					city = component.long_name;
					break;
				case 'administrative_area_level_1':
					state = component.long_name;
					break;
				case 'country':
					country = component.short_name;
					break;
				case 'postal_code':
					pincode = component.long_name;
					break;
			}
		}
		
		// Update form fields
		frm.set_value('address', place.formatted_address);
		if (address_line_1) {
			frm.set_value('address_line_1', address_line_1.trim());
		}
		if (address_line_2) {
			frm.set_value('address_line_2', address_line_2);
		}
		if (city) {
			frm.set_value('city', city);
		}
		if (state) {
			frm.set_value('state', state);
		}
		if (country) {
			frm.set_value('country', country);
		}
		if (pincode) {
			frm.set_value('pincode', pincode);
		}
		if (google_places_id) {
			frm.set_value('google_places_id', google_places_id);
		}
		
		frappe.show_alert({
			message: __('Address filled from Google Places'),
			indicator: 'green'
		}, 3);
	});
}


