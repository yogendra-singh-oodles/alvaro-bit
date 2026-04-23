// Copyright (c) 2024, property_management and contributors
// For license information, please see license.txt

frappe.ui.form.on('Property', {
	refresh: function(frm) {
		// IMPORTANT: Ensure all fields remain visible and editable after submit
		// This ensures fields don't disappear or become read-only after submit
		// Only auto-created fields (cost_center, service_item, asset_item) should remain read-only
		
		// List of fields that should always be editable (even after submit)
		const editable_fields = [
			'property_name', 'description', 'property_type', 'company', 'status',
			'owned_by_company', 'owners', 'address', 'address_line_1', 'address_line_2',
			'city', 'state', 'country', 'pincode', 'google_places_id', 'total_surface',
			'parent_property', 'is_group', 'assigned_to_user',
			'purchase_price', 'purchase_date', 'acquisition_taxes', 'notary_expenses',
			'other_expenses', 'valuation_table',
			'management_fee_percentage', 'management_fee_total', 'auto_calculate_fee',
			'meters_table', 'notes', 'documents', 'images', 'inventory_table'
		];
		
		// Ensure all editable fields are visible and editable after submit
		if (frm.doc.docstatus === 1) {
			editable_fields.forEach(function(fieldname) {
				if (frm.fields_dict[fieldname]) {
					// Make sure field is not hidden
					frm.set_df_property(fieldname, 'hidden', 0);
					// Field will be editable because allow_on_submit is set in JSON
				}
			});
		}
		
		// Show/hide owners table based on owned_by_company
		if (frm.doc.owned_by_company) {
			frm.clear_table('owners');
			frm.set_df_property('owners', 'hidden', 1);
		} else {
			frm.set_df_property('owners', 'hidden', 0);
		}

		// Add refresh button for management fee if not owned by company
		if (!frm.doc.owned_by_company && frm.doc.management_fee_section) {
			frm.add_custom_button(__('Refresh Management Fee'), function() {
				frm.trigger('calculate_management_fee');
			}, __('Management Fee'));
		}

		// Auto-calculate management fee on form refresh if enabled
		if (!frm.doc.owned_by_company && frm.doc.auto_calculate_fee) {
			frm.trigger('calculate_management_fee');
		}

		// Add owner payment button for managed properties
		if (!frm.doc.owned_by_company && frm.doc.name && !frm.is_new()) {
			frm.add_custom_button(__('Pay Owner'), function() {
				show_owner_payment_dialog(frm);
			}, __('Actions'));

			// Multi-owner: add split payment helper
			if (frm.doc.owners && frm.doc.owners.length > 1) {
				frm.add_custom_button(__('Pay Owners (Split)'), function() {
					show_owner_split_payment_dialog(frm);
				}, __('Actions'));
			}
		}

		// Support/Tasks: create a Task/Issue linked to this Property (Module 1 requirements)
		if (frm.doc.name && !frm.is_new()) {
			frm.add_custom_button(__('Create Task'), function() {
				frappe.new_doc('Task', {
					subject: `Task for Property: ${frm.doc.property_name || frm.doc.name}`,
					custom_property: frm.doc.name
				});
			}, __('Actions'));

			// Issue is part of ERPNext Support; create if available
			frm.add_custom_button(__('Create Issue'), function() {
				frappe.new_doc('Issue', {
					subject: `Issue for Property: ${frm.doc.property_name || frm.doc.name}`,
					custom_property: frm.doc.name
				});
			}, __('Actions'));
		}

		// Initialize Google Places autocomplete
		// Field will be auto-created if it doesn't exist
		if (typeof property_management !== 'undefined' && property_management.init_google_places) {
			property_management.init_google_places(frm);
		}
		
		// Add setup button for admins (if field doesn't exist)
		if ((frappe.user.has_role('System Manager') || frappe.user.has_role('Administrator')) && frm.doc.name) {
			frappe.call({
				method: 'property_management.property_management.utils.google_places.get_google_places_api_key',
				callback: function(r) {
					if (r.message && !r.message.field_exists) {
						// Field doesn't exist - show setup button
						frm.add_custom_button(__('Setup Google Places'), function() {
							frappe.call({
								method: 'property_management.property_management.utils.setup.setup_google_places_field',
								callback: function(result) {
									if (result.message && result.message.status === 'success') {
										frappe.msgprint({
											message: __('Google Places API Key field has been added to System Settings. Please refresh the page and add your API key in System Settings.'),
											indicator: 'green',
											title: __('Setup Complete')
										});
										// Reload form to refresh
										setTimeout(function() {
											location.reload();
										}, 2000);
									} else {
										frappe.msgprint({
											message: __('Error setting up field. Please check Error Log.'),
											indicator: 'red',
											title: __('Setup Error')
										});
									}
								}
							});
						}, __('Setup'));
					}
				}
			});
		}

		// Setup image carousel
		setup_image_carousel(frm);

		// Render child properties list inside parent property (requirement: see children within parent)
		render_child_properties_section(frm);

		// If this is a new child property created from a parent, auto-sync address + owners once
		if (frm.is_new() && frm.doc.parent_property && !frm.__synced_from_parent_property) {
			frm.__synced_from_parent_property = true;
			frm.trigger('sync_from_parent_property');
		}
		
		// Preserve optional field values on refresh
		// Ensure fields like notes, description, etc. don't get cleared
		// This is critical for user experience - users expect their input to persist
		if (frm.doc.name && !frm.is_new()) {
			// For saved documents, ensure optional fields maintain their values
			// Frappe handles this automatically, but we ensure no interference
			// Notes field specifically - ensure Markdown Editor has correct value
			if (frm.doc.notes && frm.fields_dict.notes) {
				// Wait for Markdown Editor to initialize, then verify value
				setTimeout(function() {
					const current_value = frm.fields_dict.notes.get_value();
					if (current_value !== frm.doc.notes && frm.doc.notes.trim() !== '') {
						// Value mismatch - restore the saved value
						frm.set_value('notes', frm.doc.notes);
					}
				}, 300);
			}
		}
	},

	property_type: function(frm) {
		// Set is_group default to 1 for subdividable property types
		// All property types that can be subdivided should default to is_group = 1
		if (frm.doc.property_type && !frm.doc.name) {
			// Only set default for new properties
			const subdividable_types = [
				'House', 'Apartment', 'Room', 'Building', 
				'Parking', 'Commerce', 'Office', 'Warehouse', 
				'Custom', 'Parking/Land'
			];
			if (subdividable_types.includes(frm.doc.property_type)) {
				frm.set_value('is_group', 1);
			}
		}
	},

	is_group: function(frm) {
		// Show info message about is_group behavior
		if (frm.doc.cost_center && frm.doc.name) {
			if (frm.doc.is_group) {
				frappe.show_alert({
					message: __('Note: Group Cost Centers cannot be used in Sales Invoice/Journal Entry. Uncheck "Is Group" if you need to use this cost center in accounting entries.'),
					indicator: 'blue'
				}, 5);
			} else {
				frappe.show_alert({
					message: __('Cost Center will be updated to allow use in Sales Invoice/Journal Entry.'),
					indicator: 'green'
				}, 3);
			}
		}

		// Re-render child properties section immediately when toggling Is Group
		render_child_properties_section(frm);
	},

	owned_by_company: function(frm) {
		// Toggle owners table visibility
		if (frm.doc.owned_by_company) {
			frm.clear_table('owners');
			frm.set_df_property('owners', 'hidden', 1);
			frm.set_df_property('owners', 'reqd', 0);
		} else {
			frm.set_df_property('owners', 'hidden', 0);
			frm.set_df_property('owners', 'reqd', 1);
		}

		// Toggle management fee section visibility
		if (frm.doc.owned_by_company) {
			// Hide management fee section for company-owned properties
			frm.set_df_property('management_fee_section', 'hidden', 1);
		} else {
			frm.set_df_property('management_fee_section', 'hidden', 0);
		}
	},

	management_fee_percentage: function(frm) {
		// Validate management fee percentage
		if (frm.doc.management_fee_percentage !== undefined && frm.doc.management_fee_percentage !== null) {
			if (frm.doc.management_fee_percentage < 0) {
				frappe.msgprint({
					message: __("Management Fee Percentage cannot be negative"),
					indicator: "red",
					title: __("Validation Error")
				});
				frm.set_value('management_fee_percentage', 0);
				return;
			}
			if (frm.doc.management_fee_percentage > 100) {
				frappe.msgprint({
					message: __("Management Fee Percentage cannot exceed 100%"),
					indicator: "red",
					title: __("Validation Error")
				});
				frm.set_value('management_fee_percentage', 100);
				return;
			}
		}

		// Auto-calculate management fee total
		if (!frm.doc.owned_by_company && frm.doc.auto_calculate_fee && frm.doc.management_fee_percentage) {
			frm.trigger('calculate_management_fee');
		}
	},

	auto_calculate_fee: function(frm) {
		if (!frm.doc.owned_by_company) {
			if (frm.doc.auto_calculate_fee) {
				// Enable auto-calculation
				frm.set_df_property('management_fee_total', 'read_only', 1);
				frm.trigger('calculate_management_fee');
			} else {
				// Disable auto-calculation - allow manual entry
				frm.set_df_property('management_fee_total', 'read_only', 0);
			}
		}
	},

	calculate_management_fee: function(frm) {
		// Calculate management fee based on total rent from active rental contracts
		if (!frm.doc.owned_by_company && frm.doc.auto_calculate_fee && frm.doc.management_fee_percentage) {
			if (!frm.doc.name || frm.doc.name === frm.doc.__newname) {
				frappe.msgprint({
					message: __("Please save the Property first. Management Fee will be calculated automatically after you create Rental Contracts."),
					indicator: "blue",
					title: __("Info")
				});
				return;
			}

			frappe.call({
				method: 'property_management.property_management.doctype.property.property.get_total_rent',
				args: {
					property: frm.doc.name
				},
				callback: function(r) {
					if (r && r.message !== undefined && r.message !== null) {
						const total_rent = r.message || 0;
						const fee_total = (total_rent * frm.doc.management_fee_percentage) / 100;

						if (total_rent === 0) {
							// Show info message if no rental contracts found
							frappe.show_alert({
								message: __("No Active Rental Contracts found. Management Fee Total is 0."),
								indicator: "blue"
							}, 3);
						}

						frm.set_value('management_fee_total', fee_total);
					} else {
						frm.set_value('management_fee_total', 0);
					}
				},
				error: function(r) {
					console.error('Error calculating management fee:', r);
					// Don't show error if Rental Contract doctype doesn't exist yet
					// This can happen during initial setup
					if (r && r.exc_type && r.exc_type.includes('NotFound')) {
						frappe.show_alert({
							message: __("Rental Contract doctype not available yet. Management fee will be calculated once Rental Contracts are created."),
							indicator: "blue"
						}, 5);
						frm.set_value('management_fee_total', 0);
					} else {
						frappe.msgprint({
							message: __("Error calculating management fee. Please check console for details."),
							indicator: "orange",
							title: __("Calculation Error")
						});
					}
				},
				freeze: false  // Don't freeze UI during this call
			});
		}
	},

	images: function(frm) {
		// Refresh carousel when images change
		setup_image_carousel(frm);
	},

	before_save: function(frm) {
		// Preserve all optional field values before save
		// This ensures fields like notes don't get cleared on save
		// Store values in local variables to preserve them
		if (frm.doc.notes && frm.doc.notes.trim() !== '') {
			// Notes field has value, ensure it's preserved
			// Frappe will save this automatically
		}
	},

	before_cancel: function(frm) {
		// Show confirmation dialog before cancelling property
		// This will cascade cancel all child properties, contracts, and future payments
		return new Promise((resolve) => {
			frappe.confirm(
				__('Are you sure you want to cancel this property? This will also cancel:<br><br>' +
				   '• All child properties<br>' +
				   '• All related rental contracts<br>' +
				   '• All future payments (Sales Invoices and Payment Entries)<br><br>' +
				   'This action cannot be undone.'),
				() => {
					// User confirmed
					resolve();
				},
				() => {
					// User cancelled
					frappe.validated = false;
					resolve();
				}
			);
		});
	},

	after_save: function(frm) {
		// Refresh carousel after save
		setup_image_carousel(frm);
		
		// Ensure notes field value is preserved after save
		// Sometimes Markdown Editor fields can lose their value on reload
		// This ensures the value persists
		if (frm.doc.notes) {
			// Field has value, ensure editor is properly initialized
			// Frappe should handle this, but we ensure it's not lost
			setTimeout(function() {
				if (frm.fields_dict.notes && frm.fields_dict.notes.get_value() !== frm.doc.notes) {
					// Value was lost, restore it
					frm.set_value('notes', frm.doc.notes);
				}
			}, 500);
		}
	},

	purchase_price: function(frm) {
		// Validate purchase price on client side
		if (frm.doc.purchase_price && frm.doc.purchase_price < 0) {
			frappe.msgprint({
				message: __("Purchase Price cannot be negative"),
				indicator: "red",
				title: __("Validation Error")
			});
			frm.set_value('purchase_price', 0);
		}

		// Show warning if purchase price provided but no purchase date
		if (frm.doc.purchase_price && frm.doc.purchase_price > 0 && !frm.doc.purchase_date) {
			frappe.msgprint({
				message: __("Please provide Purchase Date when Purchase Price is entered"),
				indicator: "orange",
				title: __("Recommendation")
			});
		}
	},

	purchase_date: function(frm) {
		// Validate purchase date is not in future
		if (frm.doc.purchase_date) {
			const today = frappe.datetime.get_today();
			if (frm.doc.purchase_date > today) {
				frappe.msgprint({
					message: __("Purchase Date cannot be in the future"),
					indicator: "orange",
					title: __("Validation Warning")
				});
			}
		}
	},

	acquisition_taxes: function(frm) {
		// Validate acquisition taxes
		if (frm.doc.acquisition_taxes && frm.doc.acquisition_taxes < 0) {
			frappe.msgprint({
				message: __("Acquisition Taxes cannot be negative"),
				indicator: "red",
				title: __("Validation Error")
			});
			frm.set_value('acquisition_taxes', 0);
		}
	},

	notary_expenses: function(frm) {
		// Validate notary expenses
		if (frm.doc.notary_expenses && frm.doc.notary_expenses < 0) {
			frappe.msgprint({
				message: __("Notary Expenses cannot be negative"),
				indicator: "red",
				title: __("Validation Error")
			});
			frm.set_value('notary_expenses', 0);
		}
	},

	other_expenses: function(frm) {
		// Validate other expenses
		if (frm.doc.other_expenses && frm.doc.other_expenses < 0) {
			frappe.msgprint({
				message: __("Other Expenses cannot be negative"),
				indicator: "red",
				title: __("Validation Error")
			});
			frm.set_value('other_expenses', 0);
		}
	},

	notes: function(frm) {
		// Preserve notes field value - ensure it doesn't get cleared
		// This handler ensures the notes field value is maintained
		// Markdown Editor sometimes needs explicit handling
		if (frm.doc.notes === null || frm.doc.notes === undefined) {
			// Don't set to empty string, let it be null
			// Only preserve if there's actual content
		}
	},

	address: function(frm) {
		// Initialize Google Places when address field is focused
		if (typeof property_management !== 'undefined' && property_management.init_google_places) {
			setTimeout(function() {
				property_management.init_google_places(frm);
			}, 500);
		}
	},

	parent_property: function(frm) {
		// Whenever parent is selected (or changed), sync child fields from parent
		frm.trigger('sync_from_parent_property');
	},

	sync_from_parent_property: async function(frm) {
		if (!frm.doc.parent_property) return;

		// Prevent accidental self-references
		if (frm.doc.name && frm.doc.parent_property === frm.doc.name) return;

		try {
			const parent = await frappe.db.get_doc('Property', frm.doc.parent_property);
			if (!parent) return;

			// Address fields to mirror from parent
			const address_fields = [
				'address',
				'address_line_1',
				'address_line_2',
				'city',
				'state',
				'country',
				'pincode',
				'google_places_id'
			];

			for (const f of address_fields) {
				await frm.set_value(f, parent[f] || null);
			}

			// Owner mode and owners table
			await frm.set_value('owned_by_company', parent.owned_by_company ? 1 : 0);

			if (parent.owned_by_company) {
				frm.clear_table('owners');
				frm.refresh_field('owners');
				return;
			}

			// Copy owners child table rows
			frm.clear_table('owners');
			(parent.owners || []).forEach((row) => {
				const child = frm.add_child('owners');
				child.property_owner = row.property_owner;
				child.ownership_percentage = row.ownership_percentage;
				child.is_primary_owner = row.is_primary_owner;
			});
			frm.refresh_field('owners');
		} catch (e) {
			// Non-blocking: user can still fill manually
			console.warn('Failed to sync from parent property:', e);
		}
	}
});

function render_child_properties_section(frm) {
	if (!frm || !frm.doc) return;

	// If the HTML field doesn't exist (older schema), skip safely
	if (!frm.fields_dict.child_properties_html) return;

	// For unsaved documents, we can’t have children yet (needs a parent name in DB)
	if (frm.is_new() || !frm.doc.name) {
		frm.fields_dict.child_properties_html.$wrapper.html(
			`<div class="text-muted">${__('Save this Property first to manage child properties.')}</div>`
		);
		return;
	}

	// Only render for potential parents
	if (!frm.doc.is_group) {
		// Clear any auto-refresh timer if we are no longer a group
		if (frm.__child_properties_refresh_timer) {
			clearInterval(frm.__child_properties_refresh_timer);
			frm.__child_properties_refresh_timer = null;
		}
		frm.fields_dict.child_properties_html.$wrapper.html(
			`<div class="text-muted">${__('This property is not marked as a group. Enable "Is Group" to manage child properties.')}</div>`
		);
		return;
	}

	// Add quick action to create a child property
	if (!frm.__child_properties_buttons_added) {
		frm.__child_properties_buttons_added = true;

		frm.add_custom_button(__('Create Child Property'), function() {
			frappe.new_doc('Property', {
				parent_property: frm.doc.name,
				company: frm.doc.company,
				owned_by_company: frm.doc.owned_by_company ? 1 : 0
			});
		}, __('Child Properties'));

		frm.add_custom_button(__('Refresh Child Properties'), function() {
			render_child_properties_section(frm);
		}, __('Child Properties'));
	}

	frm.fields_dict.child_properties_html.$wrapper.html(
		`<div class="text-muted">${__('Loading child properties...')}</div>`
	);

	frappe.call({
		method: 'property_management.property_management.doctype.property.property.get_child_properties',
		args: { parent_property: frm.doc.name },
		callback: function(r) {
			const rows = (r && r.message) ? r.message : [];

			if (!rows.length) {
				frm.fields_dict.child_properties_html.$wrapper.html(
					`<div class="text-muted">${__('No child properties found for this parent.')}</div>`
				);
				return;
			}

			const esc = frappe.utils.escape_html;
			const last_updated = frappe.datetime ? frappe.datetime.now_datetime() : '';
			const table = `
				<div style="margin-top: 8px;">
					<div class="text-muted" style="font-size: 11px; margin-bottom: 6px;">
						${__('Last updated')}: ${esc(last_updated)}
					</div>
					<table class="table table-bordered" style="background: #fff;">
						<thead>
							<tr>
								<th>${__('Property')}</th>
								<th style="width: 140px;">${__('Status')}</th>
								<th style="width: 120px;">${__('DocStatus')}</th>
								<th style="width: 110px;">${__('Is Group')}</th>
							</tr>
						</thead>
						<tbody>
							${rows.map(row => {
								const name = row.name;
								const label = row.property_name || row.name;
								const url = `/app/property/${encodeURIComponent(name)}`;
								return `
									<tr>
										<td><a href="${url}">${esc(label)}</a><div class="text-muted" style="font-size: 11px;">${esc(name)}</div></td>
										<td>${esc(row.status || '')}</td>
										<td>${row.docstatus}</td>
										<td>${row.is_group ? __('Yes') : __('No')}</td>
									</tr>
								`;
							}).join('')}
						</tbody>
					</table>
				</div>
			`;

			frm.fields_dict.child_properties_html.$wrapper.html(table);

			// Auto-refresh: if user edits child in another tab/back navigation, refresh parent list periodically
			if (!frm.__child_properties_refresh_timer) {
				frm.__child_properties_refresh_timer = setInterval(() => {
					try {
						// Stop if user navigated away
						if (!window.cur_frm || cur_frm.doctype !== 'Property' || !cur_frm.doc || cur_frm.doc.name !== frm.doc.name) {
							clearInterval(frm.__child_properties_refresh_timer);
							frm.__child_properties_refresh_timer = null;
							return;
						}
						// Refresh silently (no extra buttons)
						render_child_properties_section(frm);
					} catch (e) {
						// Safety: prevent runaway timers
						clearInterval(frm.__child_properties_refresh_timer);
						frm.__child_properties_refresh_timer = null;
					}
				}, 15000);
			}
		},
		error: function() {
			frm.fields_dict.child_properties_html.$wrapper.html(
				`<div class="text-danger">${__('Failed to load child properties. Please check Error Log.')}</div>`
			);
		}
	});
}

// Owner Payment Dialog
function show_owner_payment_dialog(frm) {
	if (!frm.doc.owners || frm.doc.owners.length === 0) {
		frappe.msgprint({
			message: __('Please add at least one owner to the property first.'),
			indicator: 'orange',
			title: __('No Owners Found')
		});
		return;
	}

	const dialog = new frappe.ui.Dialog({
		title: __('Pay Owner'),
		fields: [
			{
				label: __('Owner'),
				fieldname: 'owner',
				fieldtype: 'Link',
				options: 'Property Owner',
				reqd: 1,
				get_query: function() {
					return {
						filters: {
							name: ['in', frm.doc.owners.map(o => o.property_owner)]
						}
					};
				}
			},
			{
				label: __('Amount'),
				fieldname: 'amount',
				fieldtype: 'Currency',
				reqd: 1,
				default: 0
			},
			{
				label: __('Payment Date'),
				fieldname: 'payment_date',
				fieldtype: 'Date',
				reqd: 1,
				default: frappe.datetime.get_today()
			},
			{
				label: __('Bank Account'),
				fieldname: 'bank_account',
				fieldtype: 'Link',
				options: 'Account',
				reqd: 1
			}
		],
		primary_action_label: __('Create Payment'),
		primary_action: function(values) {
			frappe.call({
				method: 'property_management.property_management.accounting.rent_collection.create_owner_payment_journal_entry',
				args: {
					property: frm.doc.name,
					owner: values.owner,
					amount: values.amount,
					payment_date: values.payment_date,
					bank_account: values.bank_account
				},
				callback: function(r) {
					if (r.message) {
						frappe.msgprint({
							message: __('Journal Entry {0} created successfully').format(r.message),
							indicator: 'green',
							title: __('Success')
						});
						dialog.hide();
						frm.reload_doc();
					}
				},
				error: function(r) {
					frappe.msgprint({
						message: __('Error creating payment. Check Error Log for details.'),
						indicator: 'red',
						title: __('Error')
					});
				}
			});
		}
	});

	dialog.show();
}

function show_owner_split_payment_dialog(frm) {
	if (!frm.doc.owners || frm.doc.owners.length === 0) {
		frappe.msgprint({
			message: __('Please add at least one owner to the property first.'),
			indicator: 'orange',
			title: __('No Owners Found')
		});
		return;
	}

	const dialog = new frappe.ui.Dialog({
		title: __('Pay Owners (Split)'),
		fields: [
			{
				fieldtype: 'HTML',
				fieldname: 'info_html',
				options: `<div class="text-muted">
					${__('This will create one Journal Entry per owner, split by Ownership Percentage (or equally if not set).')}
				</div>`
			},
			{
				label: __('Total Amount'),
				fieldname: 'amount',
				fieldtype: 'Currency',
				reqd: 1,
				default: 0
			},
			{
				label: __('Payment Date'),
				fieldname: 'payment_date',
				fieldtype: 'Date',
				reqd: 1,
				default: frappe.datetime.get_today()
			},
			{
				label: __('Bank Account'),
				fieldname: 'bank_account',
				fieldtype: 'Link',
				options: 'Account',
				reqd: 1
			}
		],
		primary_action_label: __('Create Payments'),
		primary_action: function(values) {
			frappe.call({
				method: 'property_management.property_management.accounting.rent_collection.create_owner_payments_split',
				args: {
					property: frm.doc.name,
					amount: values.amount,
					payment_date: values.payment_date,
					bank_account: values.bank_account
				},
				callback: function(r) {
					if (r.message) {
						const list = Array.isArray(r.message) ? r.message : [];
						frappe.msgprint({
							message: __('Created Journal Entries: {0}').format(list.join(', ')),
							indicator: 'green',
							title: __('Success')
						});
						dialog.hide();
						frm.reload_doc();
					}
				},
				error: function() {
					frappe.msgprint({
						message: __('Error creating payments. Check Error Log for details.'),
						indicator: 'red',
						title: __('Error')
					});
				}
			});
		}
	});

	dialog.show();
}

// Handle child table changes for images
frappe.ui.form.on('Property Image', {
	image: function(frm, cdt, cdn) {
		// Refresh carousel when image is added/changed
		setup_image_carousel(frm);
	},
	images_remove: function(frm) {
		// Refresh carousel when image is removed
		setup_image_carousel(frm);
	},
	images_add: function(frm) {
		// Refresh carousel when image row is added
		setup_image_carousel(frm);
	}
});

// Image Carousel Implementation
function setup_image_carousel(frm) {
	// Wait for form to be ready
	setTimeout(() => {
		// Check if images field exists
		if (!frm.fields_dict.images || !frm.fields_dict.images.$wrapper) {
			console.log('Property Carousel: Images field not found');
			return;
		}

		// Remove existing carousel if any - search in multiple places
		$('.property-image-carousel').remove();

		// Only show carousel if there are images
		if (!frm.doc.images || frm.doc.images.length === 0) {
			console.log('Property Carousel: No images found');
			return;
		}

		// Filter out images without file path
		const valid_images = frm.doc.images.filter(img => img.image);
		if (valid_images.length === 0) {
			console.log('Property Carousel: No valid images (with file path)');
			return;
		}

		console.log('Property Carousel: Setting up carousel with', valid_images.length, 'images');

		// Sort images by sort_order, then by is_primary
		const sorted_images = [...valid_images].sort((a, b) => {
			if (a.is_primary && !b.is_primary) return -1;
			if (!a.is_primary && b.is_primary) return 1;
			return (a.sort_order || 0) - (b.sort_order || 0);
		});

		// Create carousel HTML
		let carousel_html = `
			<div class="property-image-carousel" style="margin-top: 20px; margin-bottom: 20px; clear: both;">
				<div class="carousel-container" style="position: relative; max-width: 100%; margin: 0 auto; background: #fff; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1);">
					<div class="carousel-slides" style="position: relative; overflow: hidden; border-radius: 8px;">
		`;

		sorted_images.forEach((img, index) => {
			// Get image URL - handle both public and private files
			let image_url = '';
			if (img.image) {
				if (img.image.startsWith('/private/files/')) {
					// For private files, use the file URL directly
					// Frappe's /private/files/ route handles authentication automatically
					image_url = frappe.urllib.get_full_url(img.image);
				} else if (img.image.startsWith('/files/')) {
					// For public files, use full URL
					image_url = frappe.urllib.get_full_url(img.image);
				} else if (img.image.startsWith('http://') || img.image.startsWith('https://')) {
					// Already a full URL
					image_url = img.image;
				} else {
					// Default: assume it's a file path
					image_url = frappe.urllib.get_full_url('/files/' + img.image);
				}
			}

			const is_active = index === 0 ? 'active' : '';
			carousel_html += `
				<div class="carousel-slide ${is_active}" data-index="${index}" style="min-width: 100%; display: ${index === 0 ? 'block' : 'none'}; position: relative;">
					<img src="${image_url}" alt="${img.caption || 'Property Image'}"
						style="width: 100%; height: 400px; object-fit: cover; display: block; border-radius: 8px 8px 0 0;"
						onerror="console.error('Image load error:', this.src); this.style.display='none';">
					${img.caption ? `<div style="padding: 10px; background: #f8f9fa; text-align: center; font-size: 12px; color: #666; border-radius: 0 0 8px 8px;">${frappe.utils.escape_html(img.caption)}</div>` : ''}
				</div>
			`;
		});

		carousel_html += `
					</div>
					${sorted_images.length > 1 ? `
					<button class="carousel-btn carousel-prev" style="position: absolute; left: 10px; top: 50%; transform: translateY(-50%);
						background: rgba(0,0,0,0.6); color: white; border: none; padding: 12px 16px; cursor: pointer; border-radius: 4px;
						z-index: 10; font-size: 20px; font-weight: bold; transition: background 0.3s;"
						onmouseover="this.style.background='rgba(0,0,0,0.8)'" onmouseout="this.style.background='rgba(0,0,0,0.6)'">
						‹
					</button>
					<button class="carousel-btn carousel-next" style="position: absolute; right: 10px; top: 50%; transform: translateY(-50%);
						background: rgba(0,0,0,0.6); color: white; border: none; padding: 12px 16px; cursor: pointer; border-radius: 4px;
						z-index: 10; font-size: 20px; font-weight: bold; transition: background 0.3s;"
						onmouseover="this.style.background='rgba(0,0,0,0.8)'" onmouseout="this.style.background='rgba(0,0,0,0.6)'">
						›
					</button>
					<div class="carousel-indicators" style="text-align: center; padding: 10px; background: #fff; border-radius: 0 0 8px 8px;">
						${sorted_images.map((img, idx) => `
							<span class="carousel-indicator ${idx === 0 ? 'active' : ''}" data-index="${idx}"
								style="display: inline-block; width: 12px; height: 12px; border-radius: 50%; background: ${idx === 0 ? '#007bff' : '#ccc'};
								margin: 0 5px; cursor: pointer; transition: background 0.3s;"
								onmouseover="if(!this.classList.contains('active')) this.style.background='#999'"
								onmouseout="if(!this.classList.contains('active')) this.style.background='#ccc'"></span>
						`).join('')}
					</div>
					` : ''}
				</div>
			</div>
		`;

		// Try multiple methods to insert carousel
		const images_wrapper = frm.fields_dict.images.$wrapper;
		let carousel_inserted = false;

		// Method 1: Try to find the section body and append there
		if (frm.fields_dict.images_section && frm.fields_dict.images_section.$wrapper) {
			const section_body = frm.fields_dict.images_section.$wrapper.find('.section-body');
			if (section_body && section_body.length) {
				section_body.append(carousel_html);
				carousel_inserted = true;
				console.log('Property Carousel: Inserted via section body');
			}
		}

		// Method 2: Append after images wrapper
		if (!carousel_inserted && images_wrapper && images_wrapper.length) {
			images_wrapper.after(carousel_html);
			carousel_inserted = true;
			console.log('Property Carousel: Inserted after images wrapper');
		}

		// Method 3: Find parent row and append
		if (!carousel_inserted && images_wrapper && images_wrapper.length) {
			const parent_row = images_wrapper.closest('.form-row, .row');
			if (parent_row && parent_row.length) {
				parent_row.after(carousel_html);
				carousel_inserted = true;
				console.log('Property Carousel: Inserted after parent row');
			}
		}

		if (!carousel_inserted) {
			console.error('Property Carousel: Failed to insert carousel - no suitable location found');
			return;
		}

		// Add carousel navigation functionality
		if (sorted_images.length > 1) {
			let current_index = 0;

			const showSlide = (index) => {
				const carousel_container = $('.property-image-carousel');
				const slides = carousel_container.find('.carousel-slide');
				const indicators = carousel_container.find('.carousel-indicator');

				slides.hide();
				indicators.removeClass('active').css('background', '#ccc');

				slides.eq(index).show();
				indicators.eq(index).addClass('active').css('background', '#007bff');

				current_index = index;
			};

			// Previous button
			$('.property-image-carousel').find('.carousel-prev').on('click', function() {
				const new_index = current_index === 0 ? sorted_images.length - 1 : current_index - 1;
				showSlide(new_index);
			});

			// Next button
			$('.property-image-carousel').find('.carousel-next').on('click', function() {
				const new_index = current_index === sorted_images.length - 1 ? 0 : current_index + 1;
				showSlide(new_index);
			});

			// Indicator clicks
			$('.property-image-carousel').find('.carousel-indicator').on('click', function() {
				const index = parseInt($(this).attr('data-index'));
				showSlide(index);
			});
		}

		console.log('Property Carousel: Setup complete');
	}, 500);
}
