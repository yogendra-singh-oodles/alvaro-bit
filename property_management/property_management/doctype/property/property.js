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
	// Remove existing carousel if any
	const existing_carousel = frm.fields_dict.images_section.$wrapper.find('.property-image-carousel');
	if (existing_carousel.length) {
		existing_carousel.remove();
	}
	
	// Only show carousel if there are images
	if (!frm.doc.images || frm.doc.images.length === 0) {
		return;
	}
	
	// Sort images by sort_order, then by is_primary
	const sorted_images = [...frm.doc.images].sort((a, b) => {
		if (a.is_primary && !b.is_primary) return -1;
		if (!a.is_primary && b.is_primary) return 1;
		return (a.sort_order || 0) - (b.sort_order || 0);
	});
	
	// Create carousel HTML
	let carousel_html = `
		<div class="property-image-carousel" style="margin-top: 15px;">
			<div class="carousel-container" style="position: relative; max-width: 100%; margin: 0 auto;">
				<div class="carousel-slides" style="display: flex; overflow: hidden; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,0.1);">
	`;
	
	sorted_images.forEach((img, index) => {
		const image_url = img.image ? frappe.utils.get_file_url(img.image) : '';
		const is_active = index === 0 ? 'active' : '';
		carousel_html += `
			<div class="carousel-slide ${is_active}" data-index="${index}" style="min-width: 100%; display: ${index === 0 ? 'block' : 'none'};">
				<img src="${image_url}" alt="${img.caption || 'Property Image'}" 
					style="width: 100%; height: 400px; object-fit: cover; display: block;">
				${img.caption ? `<div style="padding: 10px; background: #f8f9fa; text-align: center; font-size: 12px; color: #666;">${img.caption}</div>` : ''}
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
				<div class="carousel-indicators" style="text-align: center; padding: 10px;">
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
	
	// Insert carousel after images section
	const images_section = frm.fields_dict.images_section.$wrapper;
	images_section.append(carousel_html);
	
	// Add carousel navigation functionality
	if (sorted_images.length > 1) {
		let current_index = 0;
		
		const showSlide = (index) => {
			const slides = frm.fields_dict.images_section.$wrapper.find('.carousel-slide');
			const indicators = frm.fields_dict.images_section.$wrapper.find('.carousel-indicator');
			
			slides.hide();
			indicators.removeClass('active').css('background', '#ccc');
			
			slides.eq(index).show();
			indicators.eq(index).addClass('active').css('background', '#007bff');
			
			current_index = index;
		};
		
		// Previous button
		frm.fields_dict.images_section.$wrapper.find('.carousel-prev').on('click', function() {
			const new_index = current_index === 0 ? sorted_images.length - 1 : current_index - 1;
			showSlide(new_index);
		});
		
		// Next button
		frm.fields_dict.images_section.$wrapper.find('.carousel-next').on('click', function() {
			const new_index = current_index === sorted_images.length - 1 ? 0 : current_index + 1;
			showSlide(new_index);
		});
		
		// Indicator clicks
		frm.fields_dict.images_section.$wrapper.find('.carousel-indicator').on('click', function() {
			const index = parseInt($(this).attr('data-index'));
			showSlide(index);
		});
		
		// Auto-play (optional - uncomment if needed)
		// let auto_play = setInterval(() => {
		// 	const new_index = current_index === sorted_images.length - 1 ? 0 : current_index + 1;
		// 	showSlide(new_index);
		// }, 5000);
	}
}
