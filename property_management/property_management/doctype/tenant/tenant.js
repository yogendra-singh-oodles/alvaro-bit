// Copyright (c) 2024, property_management and contributors
// For license information, please see license.txt

frappe.ui.form.on('Tenant', {
	refresh: function(frm) {
		// Show info if customer is auto-created
		if (frm.doc.customer && frm.doc.tenant_name) {
			// Customer is linked, show it's ready for use
			frm.set_df_property('customer', 'description', 
				'Customer linked. Use this Customer in Sales Invoices for rent collection.'
			);
		} else if (frm.doc.tenant_name && !frm.doc.customer) {
			// Will be auto-created on save
			frm.set_df_property('customer', 'description', 
				'Customer will be auto-created from Tenant Name when you save.'
			);
		}
	},
	
	tenant_name: function(frm) {
		// If tenant name changes and customer exists, suggest updating
		if (frm.doc.customer && frm.doc.tenant_name && frm.doc.customer !== frm.doc.tenant_name) {
			// Customer name might be different from tenant name
			// This is okay, just inform user
		}
	}
});














