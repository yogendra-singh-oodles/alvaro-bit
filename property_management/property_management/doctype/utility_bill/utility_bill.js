// Copyright (c) 2024, property_management and contributors
// For license information, please see license.txt

// Helper function to fetch meter readings
function fetchMeterReadings(frm) {
	// Show loading indicator
	frappe.show_alert({
		message: __("Fetching meter readings..."),
		indicator: "blue"
	}, 2);
	
	// Call instance method using run_doc_method - explicitly pass doc to use instance method
	frappe.call({
		method: 'run_doc_method',
		args: {
			dt: frm.doctype,
			dn: frm.doc.name,
			method: 'fetch_meter_readings'
		},
		freeze: true,
		callback: function(r) {
			// Reload the entire document to show all items
			frm.reload_doc();
			
			// Force refresh the utility_items table
			if (frm.fields_dict.utility_items) {
				frm.fields_dict.utility_items.refresh();
			}
			
			if (r && r.message) {
				const msg = (typeof r.message === 'string') ? r.message : (r.message.message || __("Meter readings fetched successfully"));
				
				// Show detailed message if available
				let display_msg = msg;
				if (r.message.total_items !== undefined) {
					display_msg = __("Meter readings fetched successfully. {0} items created/updated. Please scroll down to see the Utility Items table.", [r.message.total_items]);
				}
				
				frappe.show_alert({
					message: display_msg,
					indicator: "green"
				}, 5);
				
				// Scroll to utility items section after a short delay
				setTimeout(function() {
					const utility_section = $('[data-fieldname="utility_items_section"]');
					if (utility_section.length) {
						$('html, body').animate({
							scrollTop: utility_section.offset().top - 100
						}, 500);
					}
				}, 500);
			} else {
				frappe.show_alert({
					message: __("Meter readings fetched successfully. Please check the Utility Items table below."),
					indicator: "green"
				}, 5);
			}
		},
		error: function(error) {
			console.error('Error fetching meter readings:', error);
			let error_msg = __("Error fetching meter readings. Please check if property has meter readings in the billing period.");
			if (error && error.exc) {
				if (error.exc.includes('fetch_meter_readings') || error.exc.includes('not found')) {
					error_msg = __("Method not found. Please restart bench server and reload DocType: bench restart");
				} else {
					error_msg = error.exc;
				}
			}
			frappe.msgprint({
				message: error_msg,
				indicator: "red",
				title: __("Error")
			});
		}
	});
}

function _hasValue(v) {
	return v !== undefined && v !== null && v !== '';
}

function removeEmptyUtilityItemRows(frm) {
	// If user accidentally has an empty row in the child table,
	// client-side mandatory validation blocks the first save, which prevents
	// server-side auto-generation (from transactions) from running.
	// We only remove rows that are completely empty (no account, no amount, no meter data).
	const rows = Array.isArray(frm.doc.utility_items) ? frm.doc.utility_items : [];
	if (!rows.length) return;

	const keep = rows.filter((row) => {
		const has_amount = _hasValue(row.amount);
		const has_prev = _hasValue(row.previous_reading);
		const has_curr = _hasValue(row.current_reading);
		const has_cons = _hasValue(row.consumption);
		const has_meter = _hasValue(row.meter_name) || has_prev || has_curr || has_cons;
		const has_txn = _hasValue(row.transaction_reference);
		const has_desc = _hasValue(row.description);
		const has_account = _hasValue(row.account);

		// Keep if any meaningful data exists
		return has_account || has_amount || has_meter || has_txn || has_desc;
	});

	if (keep.length === rows.length) return;

	frm.clear_table('utility_items');
	keep.forEach((row) => {
		const child = frm.add_child('utility_items');
		child.account = row.account;
		child.description = row.description;
		child.amount = row.amount;
		child.meter_name = row.meter_name;
		child.previous_reading = row.previous_reading;
		child.current_reading = row.current_reading;
		child.consumption = row.consumption;
		child.meter_reading = row.meter_reading;
		child.transaction_reference = row.transaction_reference;
	});
	frm.refresh_field('utility_items');
}

frappe.ui.form.on('Utility Bill', {
	refresh: function(frm) {
		// Add button to fetch expenses from transactions (only for saved documents)
		if (frm.doc.status === 'Draft' && frm.doc.name && !frm.doc.__unsaved && frm.doc.cost_center && frm.doc.billing_period_from && frm.doc.billing_period_to) {
			frm.add_custom_button(__('Fetch Expenses from Transactions'), function() {
				// Use run_doc_method to call instance method
				frappe.call({
					method: 'run_doc_method',
					args: {
						dt: frm.doctype,
						dn: frm.doc.name,
						method: 'fetch_expenses_from_transactions'
					},
					freeze: true,
					callback: function(r) {
						frm.reload_doc();
						if (r && r.message) {
							const msg = (typeof r.message === 'string') ? r.message : (r.message.message || __("Expenses fetched successfully"));
							frappe.show_alert({
								message: msg,
								indicator: "green"
							}, 5);
						} else {
							frappe.show_alert({
								message: __("Expenses fetched successfully"),
								indicator: "green"
							}, 3);
						}
					},
					error: function(error) {
						console.error('Error fetching expenses:', error);
						let error_msg = __("Error fetching expenses from transactions.");
						if (error && error.exc) {
							if (error.exc.includes('fetch_expenses_from_transactions') || error.exc.includes('not found')) {
								error_msg = __("Method not found. Please restart bench server: bench restart");
							} else {
								error_msg = error.exc;
							}
						}
						frappe.msgprint({
							message: error_msg,
							indicator: "red",
							title: __("Error")
						});
					}
				});
			}, __('Actions'));
		}
		
		// Add button to fetch meter readings - show when property and billing period are set (even before save)
		if (frm.doc.property && frm.doc.billing_period_from && frm.doc.billing_period_to) {
			frm.add_custom_button(__('Fetch Meter Readings'), function() {
				// For new/unsaved documents, prompt to save first
				if (!frm.doc.name || frm.doc.__unsaved || frm.doc.__islocal) {
					frappe.confirm(
						__("Please save the Utility Bill first before fetching meter readings. Do you want to save now?"),
						function() {
							// Save the document first
							frm.save().then(function() {
								// After save, fetch meter readings
								fetchMeterReadings(frm);
							});
						},
						function() {
							// User cancelled
							frappe.msgprint({
								message: __("Please save the document first, then try fetching meter readings again."),
								indicator: "orange",
								title: __("Save Required")
							});
						}
					);
					return;
				}
				
				// Document is saved, proceed with fetching
				fetchMeterReadings(frm);
			}, __('Actions'));
		} else if (frm.doc.property && (!frm.doc.billing_period_from || !frm.doc.billing_period_to)) {
			// Show button but it will prompt for billing period
			frm.add_custom_button(__('Fetch Meter Readings'), function() {
				frappe.msgprint({
					message: __("Please set Billing Period (From and To dates) first to fetch meter readings."),
					indicator: "orange",
					title: __("Billing Period Required")
				});
			}, __('Actions'));
		}
	},
	
	before_save: function(frm) {
		// Ensure blank rows don't block initial save (required for fetch/auto-generate).
		removeEmptyUtilityItemRows(frm);
	},
	
	property: function(frm) {
		// Auto-populate cost center from property
		if (frm.doc.property) {
			frappe.db.get_value('Property', frm.doc.property, 'cost_center', (r) => {
				if (r && r.cost_center) {
					frm.set_value('cost_center', r.cost_center);
				}
			});
		}
		
		// Warn user if utility items exist when property changes (they might be from old property)
		if (frm.doc.property && frm.doc.utility_items && frm.doc.utility_items.length > 0) {
			frappe.msgprint({
				message: __("Property has been changed. Existing utility items may be from the previous property. Please review and update utility items if needed, or fetch new meter readings for the new property."),
				indicator: "orange",
				title: __("Property Changed")
			});
		}
		
		// Refresh to show/hide buttons based on new property selection
		frm.refresh();
	},
	
	billing_period_from: function(frm) {
		frm.trigger('validate_billing_period');
		// Refresh to show/hide buttons when billing period is set
		frm.refresh();
	},
	
	billing_period_to: function(frm) {
		frm.trigger('validate_billing_period');
		// Refresh to show/hide buttons when billing period is set
		frm.refresh();
	},
	
	validate_billing_period: function(frm) {
		if (frm.doc.billing_period_from && frm.doc.billing_period_to) {
			if (frm.doc.billing_period_from > frm.doc.billing_period_to) {
				frappe.msgprint(__('Billing Period From cannot be after Billing Period To'));
				frm.set_value('billing_period_to', '');
			}
		}
	},
	
	allocation_method: function(frm) {
		if (frm.doc.allocation_method && frm.doc.auto_allocate) {
			// Trigger allocation when method changes
			frm.trigger('apply_allocation');
		}
	},
	
	auto_allocate: function(frm) {
		if (frm.doc.auto_allocate && frm.doc.allocation_method) {
			// Show info message about allocation
			if (frm.doc.allocation_method === "By Surface Area") {
				frappe.show_alert({
					message: __("Allocation by Surface Area will distribute costs based on property surface areas. Click Save to apply."),
					indicator: "blue"
				}, 5);
			} else if (frm.doc.allocation_method === "By Consumption") {
				frappe.show_alert({
					message: __("Allocation by Consumption will distribute costs based on meter readings. Make sure consumption values are set. Click Save to apply."),
					indicator: "blue"
				}, 5);
			}
			frm.trigger('apply_allocation');
		} else if (!frm.doc.auto_allocate) {
			frappe.show_alert({
				message: __("Auto allocation disabled. You can manually adjust amounts."),
				indicator: "orange"
			}, 3);
		}
	},
	
	apply_allocation: function(frm) {
		// Trigger allocation calculation on server-side by saving
		// Allocation happens in validate method
		if (frm.doc.property && frm.doc.allocation_method && frm.doc.auto_allocate) {
			// Don't auto-save, let user click Save button
			// Just refresh the form to show updated values
			frappe.show_alert({
				message: __("Click Save to apply allocation calculation."),
				indicator: "blue"
			}, 3);
		}
	},
	
	// Removed fetch_meter_readings trigger - now handled by button directly
	
	calculate_total: function(frm) {
		let total = 0;
		(frm.doc.utility_items || []).forEach(function(item) {
			total += flt(item.amount) || 0;
		});
		frm.set_value('total_amount', total);
	}
});

frappe.ui.form.on('Utility Bill Item', {
	amount: function(frm, cdt, cdn) {
		frm.trigger('calculate_total');
	},
	
	current_reading: function(frm, cdt, cdn) {
		let row = locals[cdt][cdn];
		if (row.current_reading && row.previous_reading) {
			row.consumption = flt(row.current_reading) - flt(row.previous_reading);
			frm.refresh_field('utility_items');
		}
	},
	
	previous_reading: function(frm, cdt, cdn) {
		let row = locals[cdt][cdn];
		if (row.current_reading && row.previous_reading) {
			row.consumption = flt(row.current_reading) - flt(row.previous_reading);
			frm.refresh_field('utility_items');
		}
	},
	
	utility_items_remove: function(frm) {
		frm.trigger('calculate_total');
	}
});














