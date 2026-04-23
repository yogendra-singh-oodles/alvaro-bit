import frappe


def _ensure_custom_field(dt: str, field: dict) -> None:
	if not frappe.db.exists("DocType", dt):
		return

	if frappe.db.exists("Custom Field", {"dt": dt, "fieldname": field["fieldname"]}):
		return

	frappe.get_doc({"doctype": "Custom Field", "dt": dt, **field}).insert(ignore_permissions=True)


def _ensure_server_script(
	name: str, reference_doctype: str, doctype_event: str, script_type: str, script: str
) -> None:
	existing = frappe.db.get_value("Server Script", name, "name")
	if existing:
		doc = frappe.get_doc("Server Script", existing)
		doc.reference_doctype = reference_doctype
		doc.doctype_event = doctype_event
		doc.script_type = script_type
		doc.script = script
		doc.disabled = 0
		doc.save(ignore_permissions=True)
		return

	frappe.get_doc(
		{
			"doctype": "Server Script",
			"name": name,
			"script_type": script_type,
			"reference_doctype": reference_doctype,
			"doctype_event": doctype_event,
			"disabled": 0,
			"script": script,
		}
	).insert(ignore_permissions=True)


def _create_custom_fields() -> None:
	fields = {
		"Sales Order": [
			{
				"fieldname": "appointment_time",
				"label": "Appointment Time",
				"fieldtype": "Time",
				"insert_after": "delivery_date",
			},
			{
				"fieldname": "service_address",
				"label": "Service Address",
				"fieldtype": "Small Text",
				"insert_after": "appointment_time",
			},
			{
				"fieldname": "booking_ref_id",
				"label": "Booking Reference ID",
				"fieldtype": "Data",
				"insert_after": "service_address",
				"unique": 1,
			},
			{
				"fieldname": "service_territory",
				"label": "Service Territory",
				"fieldtype": "Link",
				"options": "Territory",
				"insert_after": "booking_ref_id",
			},
		],
		"Project": [
			{
				"fieldname": "custom_sales_order",
				"label": "Sales Order",
				"fieldtype": "Link",
				"options": "Sales Order",
				"insert_after": "customer",
			},
			{
				"fieldname": "custom_booking_ref",
				"label": "Booking Reference ID",
				"fieldtype": "Data",
				"insert_after": "custom_sales_order",
			},
		],
		"Task": [
			{
				"fieldname": "custom_sales_order",
				"label": "Sales Order",
				"fieldtype": "Link",
				"options": "Sales Order",
				"insert_after": "project",
			},
			{
				"fieldname": "custom_customer",
				"label": "Customer",
				"fieldtype": "Link",
				"options": "Customer",
				"insert_after": "custom_sales_order",
			},
			{
				"fieldname": "invoice_created",
				"label": "Invoice Created",
				"fieldtype": "Check",
				"insert_after": "custom_customer",
				"read_only": 1,
				"default": "0",
			},
		],
		"Employee": [
			{
				"fieldname": "custom_territory",
				"label": "Service Territory",
				"fieldtype": "Link",
				"options": "Territory",
				"insert_after": "branch",
			}
		],
	}

	for dt, dt_fields in fields.items():
		for field in dt_fields:
			_ensure_custom_field(dt, field)


def _create_server_scripts() -> None:
	sales_order_script = """
if not doc.items:
    frappe.throw("Sales Order requires at least one service item.")

if not frappe.db.exists("Project", {"custom_sales_order": doc.name}):
    project = frappe.new_doc("Project")
    project.project_name = f"Service - {doc.name}"
    project.customer = doc.customer
    project.expected_start_date = doc.delivery_date or frappe.utils.nowdate()
    project.custom_sales_order = doc.name
    project.custom_booking_ref = doc.get("booking_ref_id") or ""
    project.insert(ignore_permissions=True)

    task = frappe.new_doc("Task")
    task.project = project.name
    task.subject = f"{doc.items[0].item_name} for {doc.customer}"
    task.exp_start_date = doc.delivery_date or frappe.utils.nowdate()
    task.description = doc.get("service_address") or ""
    task.custom_sales_order = doc.name
    task.custom_customer = doc.customer
    task.insert(ignore_permissions=True)
"""

	task_script = """
if doc.status == "Completed" and not doc.get("invoice_created"):
    so_name = doc.get("custom_sales_order")
    if not so_name and doc.project:
        so_name = frappe.db.get_value("Project", doc.project, "custom_sales_order")

    if so_name:
        existing_invoice = frappe.db.exists(
            "Sales Invoice Item", {"sales_order": so_name, "docstatus": ["!=", 2]}
        )
        if existing_invoice:
            doc.db_set("invoice_created", 1)
        else:
            si_name = frappe.call(
                "service_rental_poc.api.create_invoice_from_sales_order", sales_order=so_name
            )
            if si_name:
                doc.db_set("invoice_created", 1)
"""

	_ensure_server_script(
		name="SRP - Auto Create Project Task on SO Submit",
		reference_doctype="Sales Order",
		doctype_event="After Submit",
		script_type="DocType Event",
		script=sales_order_script.strip(),
	)
	_ensure_server_script(
		name="SRP - Auto Create Invoice on Task Completion",
		reference_doctype="Task",
		doctype_event="Before Save",
		script_type="DocType Event",
		script=task_script.strip(),
	)


def run_poc_bootstrap() -> None:
	_create_custom_fields()
	_create_server_scripts()


@frappe.whitelist()
def get_poc_status() -> dict:
	return {
		"service_feedback_doctype": bool(frappe.db.exists("DocType", "Service Feedback")),
		"sales_order_script": bool(
			frappe.db.exists("Server Script", "SRP - Auto Create Project Task on SO Submit")
		),
		"task_script": bool(
			frappe.db.exists("Server Script", "SRP - Auto Create Invoice on Task Completion")
		),
		"sales_order_fields": {
			"appointment_time": bool(
				frappe.db.exists("Custom Field", {"dt": "Sales Order", "fieldname": "appointment_time"})
			),
			"service_address": bool(
				frappe.db.exists("Custom Field", {"dt": "Sales Order", "fieldname": "service_address"})
			),
			"booking_ref_id": bool(
				frappe.db.exists("Custom Field", {"dt": "Sales Order", "fieldname": "booking_ref_id"})
			),
			"service_territory": bool(
				frappe.db.exists("Custom Field", {"dt": "Sales Order", "fieldname": "service_territory"})
			),
		},
		"project_fields": {
			"custom_sales_order": bool(
				frappe.db.exists("Custom Field", {"dt": "Project", "fieldname": "custom_sales_order"})
			),
			"custom_booking_ref": bool(
				frappe.db.exists("Custom Field", {"dt": "Project", "fieldname": "custom_booking_ref"})
			),
		},
		"task_fields": {
			"custom_sales_order": bool(
				frappe.db.exists("Custom Field", {"dt": "Task", "fieldname": "custom_sales_order"})
			),
			"custom_customer": bool(
				frappe.db.exists("Custom Field", {"dt": "Task", "fieldname": "custom_customer"})
			),
			"invoice_created": bool(
				frappe.db.exists("Custom Field", {"dt": "Task", "fieldname": "invoice_created"})
			),
		},
		"employee_fields": {
			"custom_territory": bool(
				frappe.db.exists("Custom Field", {"dt": "Employee", "fieldname": "custom_territory"})
			),
		},
	}


@frappe.whitelist()
def run_end_to_end_smoke_test() -> dict:
	"""Run an automated smoke test for the POC flow."""
	results = {
		"customer_created": False,
		"item_ready": False,
		"sales_order_submitted": False,
		"project_created": False,
		"task_created": False,
		"invoice_created": False,
		"payment_entry_draft_created": False,
		"service_feedback_created": False,
		"sales_order": None,
		"project": None,
		"task": None,
		"sales_invoice": None,
		"errors": [],
	}

	booking_ref = f"POC-SMOKE-{frappe.generate_hash(length=8)}"
	customer_name = f"POC Customer {booking_ref[-4:]}"
	item_code = "POC-HOUSE-CLEANING-2BHK"
	territory = frappe.db.get_single_value("Selling Settings", "territory") or "All Territories"
	company = frappe.defaults.get_global_default("company")
	fiscal_year_dates = frappe.db.get_value(
		"Fiscal Year", {"disabled": 0}, ["year_start_date", "year_end_date"], as_dict=True
	)
	posting_date = frappe.utils.nowdate()
	if fiscal_year_dates and fiscal_year_dates.year_start_date:
		posting_date = str(fiscal_year_dates.year_start_date)

	try:
		# Customer
		customer = frappe.db.get_value("Customer", {"customer_name": customer_name}, "name")
		if not customer:
			customer_doc = frappe.get_doc(
				{
					"doctype": "Customer",
					"customer_name": customer_name,
					"customer_type": "Individual",
					"customer_group": frappe.db.get_single_value("Selling Settings", "customer_group")
					or "Commercial",
					"territory": territory,
				}
			)
			customer_doc.insert(ignore_permissions=True)
			customer = customer_doc.name
		results["customer_created"] = bool(customer)

		# Service item
		if not frappe.db.exists("Item", item_code):
			item_doc = frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": item_code,
					"item_name": "POC House Cleaning - 2BHK",
					"item_group": "Services",
					"stock_uom": "Nos",
					"is_stock_item": 0,
					"is_sales_item": 1,
					"standard_rate": 999,
				}
			)
			item_doc.insert(ignore_permissions=True)
		results["item_ready"] = True

		# Sales Order
		so = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"customer": customer,
				"company": company,
				"transaction_date": posting_date,
				"delivery_date": posting_date,
				"appointment_time": "10:00:00",
				"service_address": "Smoke Test Address",
				"booking_ref_id": booking_ref,
				"service_territory": territory,
				"items": [{"item_code": item_code, "qty": 1, "rate": 999}],
			}
		)
		so.insert(ignore_permissions=True)
		so.submit()
		results["sales_order_submitted"] = True
		results["sales_order"] = so.name

		project = frappe.db.get_value("Project", {"custom_sales_order": so.name}, "name")
		results["project_created"] = bool(project)
		results["project"] = project

		task = frappe.db.get_value("Task", {"custom_sales_order": so.name}, "name")
		results["task_created"] = bool(task)
		results["task"] = task

		if task:
			task_doc = frappe.get_doc("Task", task)
			task_doc.status = "Completed"
			task_doc.save(ignore_permissions=True)

		sales_invoice = frappe.db.get_value("Sales Invoice Item", {"sales_order": so.name}, "parent")
		results["invoice_created"] = bool(sales_invoice)
		results["sales_invoice"] = sales_invoice

		if sales_invoice:
			# Commit so payment helper reads latest outstanding in a fresh transaction context.
			frappe.db.commit()
			si_docstatus, outstanding_amount = frappe.db.get_value(
				"Sales Invoice", sales_invoice, ["docstatus", "outstanding_amount"]
			)
			if si_docstatus == 1 and (outstanding_amount or 0) > 0:
				try:
					pe_result = frappe.call(
						"service_rental_poc.api.create_payment_entry_for_invoice",
						sales_invoice=sales_invoice,
					)
					if pe_result and pe_result.get("status") in {"created", "existing", "already_paid"}:
						results["payment_entry_draft_created"] = True
				except Exception:
					results["errors"].append(frappe.get_traceback())

		if so and customer:
			try:
				sf = frappe.get_doc(
					{
						"doctype": "Service Feedback",
						"sales_order": so.name,
						"customer": customer,
						"rating": 5,
						"comments": "Smoke test feedback",
					}
				)
				sf.insert(ignore_permissions=True)
				results["service_feedback_created"] = True
			except Exception:
				results["errors"].append(frappe.get_traceback())

		frappe.db.commit()
	except Exception:
		results["errors"].append(frappe.get_traceback())

	return results
