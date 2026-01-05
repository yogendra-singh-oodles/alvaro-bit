// Copyright (c) 2024, property_management and contributors
// For license information, please see license.txt

frappe.ui.form.on('Property', {
	refresh: function(frm) {
		// Show/hide owners table based on owned_by_company
		if (frm.doc.owned_by_company) {
			frm.clear_table('owners');
			frm.set_df_property('owners', 'hidden', 1);
		} else {
			frm.set_df_property('owners', 'hidden', 0);
		}
		
		// Setup image carousel
		setup_image_carousel(frm);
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
	},
	
	management_fee_percentage: function(frm) {
		// Auto-calculate management fee total
		if (frm.doc.auto_calculate_fee && frm.doc.management_fee_percentage) {
			// This will be calculated based on rent from rental contract
			// For now, just trigger calculation
			frm.trigger('calculate_management_fee');
		}
	},
	
	auto_calculate_fee: function(frm) {
		if (frm.doc.auto_calculate_fee) {
			frm.trigger('calculate_management_fee');
		}
	},
	
	calculate_management_fee: function(frm) {
		// Calculate management fee based on total rent from active rental contracts
		if (frm.doc.auto_calculate_fee && frm.doc.management_fee_percentage) {
			frappe.call({
				method: 'property_management.property_management.doctype.property.property.get_total_rent',
				args: {
					property: frm.doc.name
				},
				callback: function(r) {
					if (r.message) {
						const total_rent = r.message;
						const fee_total = (total_rent * frm.doc.management_fee_percentage) / 100;
						frm.set_value('management_fee_total', fee_total);
					}
				}
			});
		}
	},
	
	images: function(frm) {
		// Refresh carousel when images change
		setup_image_carousel(frm);
	},
	
	after_save: function(frm) {
		// Refresh carousel after save
		setup_image_carousel(frm);
	}
});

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
