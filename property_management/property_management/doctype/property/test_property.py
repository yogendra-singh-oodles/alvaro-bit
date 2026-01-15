# Copyright (c) 2026, yogendra and Contributors
# See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe import _


class TestProperty(FrappeTestCase):
	def setUp(self):
		"""Set up test data"""
		# Create test company if not exists
		if not frappe.db.exists("Company", "Test Company"):
			frappe.get_doc({
				"doctype": "Company",
				"company_name": "Test Company",
				"abbr": "TC",
				"default_currency": "INR",
				"country": "India"
			}).insert(ignore_permissions=True)
	
	def test_purchase_price_positive_value(self):
		"""Test that positive purchase price saves correctly"""
		property_doc = frappe.get_doc({
			"doctype": "Property",
			"property_name": "Test Property Purchase Price",
			"property_type": "House",
			"company": "Test Company",
			"status": "Vacant",
			"address": "123 Test Street",
			"total_surface": 100.0,
			"owned_by_company": 1,
			"purchase_price": 500000,
			"purchase_date": "2024-01-15"
		})
		
		# Should save without error
		property_doc.insert(ignore_permissions=True)
		
		# Verify value is saved
		self.assertEqual(property_doc.purchase_price, 500000)
		self.assertEqual(property_doc.purchase_date, "2024-01-15")
		
		# Cleanup
		property_doc.delete(ignore_permissions=True)
	
	def test_purchase_price_negative_validation(self):
		"""Test that negative purchase price is rejected"""
		property_doc = frappe.get_doc({
			"doctype": "Property",
			"property_name": "Test Property Negative Price",
			"property_type": "House",
			"company": "Test Company",
			"status": "Vacant",
			"address": "123 Test Street",
			"total_surface": 100.0,
			"owned_by_company": 1,
			"purchase_price": -1000
		})
		
		# Should raise validation error
		with self.assertRaises(frappe.ValidationError):
			property_doc.insert(ignore_permissions=True)
	
	def test_expenses_negative_validation(self):
		"""Test that negative expenses are rejected"""
		property_doc = frappe.get_doc({
			"doctype": "Property",
			"property_name": "Test Property Negative Expenses",
			"property_type": "House",
			"company": "Test Company",
			"status": "Vacant",
			"address": "123 Test Street",
			"total_surface": 100.0,
			"owned_by_company": 1,
			"acquisition_taxes": -500
		})
		
		# Should raise validation error
		with self.assertRaises(frappe.ValidationError):
			property_doc.insert(ignore_permissions=True)
	
	def test_financial_data_optional(self):
		"""Test that financial data fields are optional"""
		property_doc = frappe.get_doc({
			"doctype": "Property",
			"property_name": "Test Property No Financial Data",
			"property_type": "House",
			"company": "Test Company",
			"status": "Vacant",
			"address": "123 Test Street",
			"total_surface": 100.0,
			"owned_by_company": 1
			# No financial data fields
		})
		
		# Should save without error (fields are optional)
		property_doc.insert(ignore_permissions=True)
		
		# Verify fields are None/empty
		self.assertIsNone(property_doc.purchase_price)
		self.assertIsNone(property_doc.purchase_date)
		
		# Cleanup
		property_doc.delete(ignore_permissions=True)
	
	def test_complete_financial_data(self):
		"""Test saving complete financial data"""
		property_doc = frappe.get_doc({
			"doctype": "Property",
			"property_name": "Test Property Complete Financial",
			"property_type": "House",
			"company": "Test Company",
			"status": "Vacant",
			"address": "123 Test Street",
			"total_surface": 100.0,
			"owned_by_company": 1,
			"purchase_price": 500000,
			"purchase_date": "2024-01-15",
			"acquisition_taxes": 5000,
			"notary_expenses": 2000,
			"other_expenses": 1000
		})
		
		# Should save without error
		property_doc.insert(ignore_permissions=True)
		
		# Verify all values are saved
		self.assertEqual(property_doc.purchase_price, 500000)
		self.assertEqual(property_doc.acquisition_taxes, 5000)
		self.assertEqual(property_doc.notary_expenses, 2000)
		self.assertEqual(property_doc.other_expenses, 1000)
		
		# Cleanup
		property_doc.delete(ignore_permissions=True)
	
	def tearDown(self):
		"""Clean up test data"""
		# Delete test properties
		frappe.db.sql("""
			DELETE FROM `tabProperty`
			WHERE property_name LIKE 'Test Property%'
		""", ignore_permissions=True)
		frappe.db.commit()
