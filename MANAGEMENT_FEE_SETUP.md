## Management Fee: Setup & What’s Implemented

This app implements Management Fee as a **separate service** (not mixed with rent), with support for:

- **Fee types**: Fixed Monthly, % of Collected Rent, Hybrid (Fixed + %), One-off Letting/Onboarding, Maintenance Management Fee, and Manual/Performance-based (manual amount).
- **Invoiced to**: Landlord or Tenant.
- **Posting methods**:
  - **Journal Entry** (only for “On Rent Collected” flows, deducting from **Client Funds Payable**)
  - **Sales Invoice** (invoices Landlord/Tenant as Customer)
- **VAT**: per rule VAT rate + VAT account; VAT can also be defaulted from Property Accounting Settings.
- **Audit trail**: every generated fee creates a `Management Fee Entry` record for traceability and de-duplication.
- **Multi-owner**: Landlord invoices can be split across owners by ownership percentage.

### Prerequisites

- Ensure `Property Accounting Settings` is configured for your company:
  - **Client Funds Payable Account**
  - **Property Management Fees Account**
  - **Default Bank Account** (used for rent collection JE if no bank account can be derived)
  - **Management Fee Item** (required if any rule uses Sales Invoice)
  - **Management Fee VAT Account** (optional default VAT account)

### Owner / Tenant Customer mapping

- **Tenant**: `Tenant.customer` is auto-created on save (already in the app).
- **Owner**: `Property Owner.customer` is auto-created on save (added as part of management fee work).

If you want to invoice landlords/tenants, make sure these customers exist and are linked.

### How to configure Management Fee rules

1. Create a **Management Contract** for a Property (submit it to activate).
2. Add one or more **Fee Rules**:
   - **Trigger Event**
     - `On Rent Collected`: uses the collected rent amount (from Payment Entry / POS Sales Invoice)
     - `Monthly Scheduled`: runs monthly via scheduler; computes on **previous month**
     - `On Contract Start`: runs when Rental Contract is submitted
     - `On Maintenance Vendor Bill`: runs when Purchase Invoice is submitted (matched by Cost Center → Property)
   - **Posting Method**
     - `Sales Invoice` to invoice Landlord/Tenant
     - `Journal Entry` is supported only for `On Rent Collected` (deduct from Client Funds Payable)
   - **VAT**: set VAT rate (%) and VAT account, if required

### Scheduler behavior (Monthly Scheduled)

Monthly scheduled rules run via the app scheduler:

- Hook: `property_management.property_management.management_fee.hooks.on_monthly_scheduler`
- Period: **previous month** (start/end stored on `Management Fee Entry`)

### Where to look for generated records

- **Management Fee Entry**: `Property Management > Management Fee Entry`
- **Sales Invoice** / **Journal Entry** references are stored on the entry.

