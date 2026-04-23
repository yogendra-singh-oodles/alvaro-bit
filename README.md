### Service Rental POC

Service booking POC app for ERPNext.

### Installation

You can install this app using the [bench](https://github.com/frappe/bench) CLI:

```bash
cd $PATH_TO_YOUR_BENCH
bench --site <your-site> install-app service_rental_poc
bench --site <your-site> execute 'service_rental_poc.setup.bootstrap.run_poc_bootstrap'
```

### What this app configures automatically

- Creates custom DocType: `Service Feedback`
  - `sales_order` (Link -> Sales Order)
  - `customer` (Link -> Customer)
  - `technician` (Link -> Employee)
  - `rating` (Int, validated 1-5)
  - `comments` (Text)
- Adds Sales Order custom fields:
  - `appointment_time` (Time)
  - `service_address` (Small Text)
  - `booking_ref_id` (Data, unique)
  - `service_territory` (Link -> Territory)
- Adds Project custom fields:
  - `custom_sales_order` (Link -> Sales Order)
  - `custom_booking_ref` (Data)
- Adds Task custom fields:
  - `custom_sales_order` (Link -> Sales Order)
  - `custom_customer` (Link -> Customer)
  - `invoice_created` (Check, read-only)
- Adds Employee custom field:
  - `custom_territory` (Link -> Territory)
- Creates server scripts:
  - `SRP - Auto Create Project Task on SO Submit`
  - `SRP - Auto Create Invoice on Task Completion`

### End-to-end flow covered

1. App/ERP user creates Sales Order with service item(s).
2. On submit, system auto-creates Project + Task.
3. Technician is assigned on Task.
4. On Task status `Completed`, Sales Invoice is auto-created and submitted.
5. Payment Entry can be posted against generated invoice.
6. Service Feedback can be captured against the booking.

### API payload examples

#### Create Customer

```bash
curl -X POST https://<your-site>/api/resource/Customer \
  -H "Authorization: token <api_key>:<api_secret>" \
  -H "Content-Type: application/json" \
  -d '{
    "customer_name": "John Doe",
    "customer_type": "Individual",
    "customer_group": "Commercial",
    "territory": "North Delhi"
  }'
```

#### Create Sales Order (booking)

```bash
curl -X POST https://<your-site>/api/resource/Sales%20Order \
  -H "Authorization: token <api_key>:<api_secret>" \
  -H "Content-Type: application/json" \
  -d '{
    "customer": "John Doe",
    "delivery_date": "2026-04-30",
    "appointment_time": "10:00:00",
    "service_address": "123 Main St, Delhi",
    "booking_ref_id": "APP-1001",
    "service_territory": "North Delhi",
    "items": [
      {
        "item_code": "House Cleaning - 2BHK",
        "qty": 1,
        "rate": 999
      }
    ]
  }'
```

#### Mark Task completed

```bash
curl -X PUT https://<your-site>/api/resource/Task/<task-name> \
  -H "Authorization: token <api_key>:<api_secret>" \
  -H "Content-Type: application/json" \
  -d '{"status": "Completed"}'
```

#### Create Payment Entry

```bash
curl -X POST https://<your-site>/api/resource/Payment%20Entry \
  -H "Authorization: token <api_key>:<api_secret>" \
  -H "Content-Type: application/json" \
  -d '{
    "payment_type": "Receive",
    "party_type": "Customer",
    "party": "John Doe",
    "company": "<company>",
    "paid_to": "<bank-account>",
    "paid_amount": 999,
    "received_amount": 999,
    "references": [
      {
        "reference_doctype": "Sales Invoice",
        "reference_name": "<sales-invoice-name>",
        "allocated_amount": 999
      }
    ]
  }'
```

#### Create Service Feedback

```bash
curl -X POST https://<your-site>/api/resource/Service%20Feedback \
  -H "Authorization: token <api_key>:<api_secret>" \
  -H "Content-Type: application/json" \
  -d '{
    "sales_order": "SAL-ORD-0001",
    "customer": "John Doe",
    "technician": "HR-EMP-0001",
    "rating": 5,
    "comments": "Technician arrived on time and service quality was great."
  }'
```

### Quick verification

Run:

```bash
bench --site <your-site> execute 'service_rental_poc.setup.bootstrap.get_poc_status'
```

Expected response keys should all be `true`.

### License

mit
