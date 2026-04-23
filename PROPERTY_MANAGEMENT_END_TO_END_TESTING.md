## Property Management App — End-to-End Testing (Spoon-feeding Guide)

Ye document aapko **complete end-to-end testing** karne ke liye step-by-step guide deta hai — taaki aap verify kar sako ki jo implementation abhi tak hui hai, wo **sahi chal rahi hai ya nahi**, aur kaun sa doctype kis cheez se **link** hai.

> Recommendation: ye testing **sandbox / test site** me karein. Cancellation / accounting entries production me risky ho sakti hain.

---

## 1) High-level “Link Map” (kya kis se connected hai)

### Core doctypes
- **Property**
  - Auto-creates: **Cost Center** + **Service Item (rental)** and **Asset Item (only if Owned by Company)**
  - Has: owners table (managed properties), meters, inventory, images carousel, etc.
- **Tenant**
  - Auto-creates: **Customer** (ERPNext Customer) if `customer` blank.
- **Rental Contract**
  - Links: **Property** + **Tenant**
  - Can generate: **Installments** (child table)
  - Can auto-create: **Future Sales Invoices** (Draft) for future installments
  - Updates: Property’s management fee total (for managed properties)
- **Sales Invoice**
  - Created from Rental Contract installments (optional)
  - Has Custom Field (created by app install): **`custom_rental_contract`** (Link to Rental Contract)
  - Contains item row: **Property’s Service Item** with **Property Cost Center**
- **Payment Entry**
  - When submitted (Receive) against Sales Invoice, it can update installment status to **Paid**
- **Journal Entry**
  - Managed-rent accounting flow creates JEs:
    - Step A (Rent collection): Dr Bank, Cr Client Funds Payable
    - Step B (Management fee): Dr Client Funds Payable, Cr Management Fees Earned
    - Step C (Owner payment): Dr Client Funds Payable, Cr Bank (manual via Property button)
- **Utility Bill**
  - Links: Property + Cost Center + Billing period
  - Can pull expenses from **GL Entry** based on Property cost center + date range
  - Can fetch meter readings from Property and compute consumption

### Important implementation behavior to know (for testing)
- Hooks are enabled in app (`hooks.py`):
  - **Sales Invoice on_submit** → triggers managed-rent JE creation (Step A + Step B) for **managed** properties only.
  - **Payment Entry on_submit** → also triggers managed-rent JE creation (Step A + Step B) for **managed** properties only.

> **Caution:** Current implementation does NOT check “already created JE” — so if you submit both Sales Invoice and then Payment Entry, you may create duplicate JEs. Testing me aapko ye explicitly verify karna hai (see section 6.6).

---

## 2) Pre-requisites (pehle ye ensure karo)

### 2.1 Roles/Permissions
- User ko **Property Manager** role assign ho (otherwise doctypes hidden / permission denied).

### 2.2 ERPNext accounting basics required
For managed-rent flow you need these accounts (non-group):
- **Bank account** (Account Type: Bank)
- **Client Funds Payable** (Root Type: Liability, Type: Current Liability)  
  Example: `Client Funds Payable - <Company Abbr>`
- **Property Management Fees Earned** (Root Type: Income)

### 2.3 Property Accounting Settings (mandatory for managed-rent JEs)
Go to: **Property Management > Property Accounting Settings**
- Set:
  - **Company**
  - **Client Funds Payable Account**
  - **Property Management Fees Account**
  - **Default Bank Account**

If you skip this: Sales Invoice/Payment Entry submit will show warning and JEs won’t be created.

### 2.4 Item Groups + Asset Categories
App auto-creates Item Groups if missing (Residential Real Estate / Mixed Real Estate / Commercial Real Estate).

Asset Item creation (company-owned property) needs **Asset Category** to exist (with accounts configured).  
If Asset Category missing, app will **skip asset item** and show orange message (expected).

---

## 3) Test Data (copy-paste names)

Use these sample records to avoid confusion:
- **Company**: `PM Test Company` (abbr: `PMT`) *(if already you have company, use it)*
- **Property Owner**: `Owner One`
- **Tenant**: `Tenant One`
- **Property (Managed)**: `PM-Managed-Property-1`
- **Property (Owned)**: `PM-Owned-Property-1`

---

## 4) E2E Test #1 — Property (Company-Owned) flow

### 4.1 Create Property (Owned by Company)
Go to: **Property Management > Property > New**
- Property Name: `PM-Owned-Property-1`
- Property Type: House
- Company: your test company
- Status: Vacant
- Address: any text
- Total Surface: 100
- ✅ Tick **Owned by Company**
- Save

**Expected:**
- Owners table hidden/cleared.
- Management Fee section hidden (because owned by company).

### 4.2 Submit Property (automation check)
Click **Submit**.

**Expected after submit (in Auto-Created section):**
- `cost_center` set (and `cost_center_id` like `CC-H-001`)
- `service_item` set (item code like `ITS-H-001`)
- `asset_item`:
  - If Asset Category exists → should be set (item code like `ITA-H-001`)
  - If Asset Category doesn’t exist → you should see a message that it is skipped (acceptable)

### 4.3 Verify Cost Center tree behavior (parent/child)
If this property has **Parent Property**, then created cost center’s parent should be parent property’s cost center.  

### 4.4 Verify “Company-owned” accounting behavior
Now create a **Sales Invoice** manually for this property’s **service item** and submit it.

**Expected:**
- Because Property is **Owned by Company**, app should **SKIP** managed-rent JE creation and show a blue message like:
  - “company-owned… JE skipped (only for managed properties)”

This confirms the managed-rent accounting flow is applied **only** to managed properties.

---

## 5) E2E Test #2 — Property (Managed on behalf of owner) flow

### 5.1 Create Property Owner
Go to: **Property Management > Property Owner > New**
- Owner Name: `Owner One`
- Status: Active
- Save

### 5.2 Create Managed Property
Go to: **Property Management > Property > New**
- Property Name: `PM-Managed-Property-1`
- Property Type: Apartment
- Company: your test company
- Status: Vacant
- Address: any text
- Total Surface: 80
- ✅ Ensure **Owned by Company** is **UNTICKED**
- Owners table:
  - Add 1 row:
    - Owner = `Owner One`
    - Ownership % = 100
    - Is Primary Owner = ✅
- Management Fee:
  - Management Fee Percentage = 10
  - Auto Calculate Fee = ✅
- Save

**Expected:**
- Owners table visible + required (because owned_by_company = 0)
- Management Fee section visible

### 5.3 Submit Managed Property (automation check)
Click **Submit**.

**Expected after submit:**
- `cost_center` and `cost_center_id` created
- `service_item` created
- ✅ `asset_item` should remain **blank** (because managed property)

### 5.4 Verify “Pay Owner” button is available
Open same Property.

**Expected:**
- You should see **Pay Owner** button (in Actions).
  - (If not visible: confirm property is not owned_by_company and is saved/submitted.)

---

## 6) E2E Test #3 — Rental Contract → Installments → Sales Invoices → Payment

### 6.1 Create Tenant (and verify Customer auto-creation)
Go to: **Property Management > Tenant > New**
- Tenant Name: `Tenant One`
- Company: your test company (optional but recommended)
- Email / Phone: optional
- Save

**Expected:**
- On save, system should create a **Customer** automatically and fill `customer` field.
  - You should see a green message like “Customer ‘…’ created automatically for Tenant”.

### 6.2 Create Rental Contract (for Managed Property)
Go to: **Property Management > Rental Contract > New**
- Property = `PM-Managed-Property-1`
- Tenant = `Tenant One`
- Owner (field in contract) = type: `Owner One` *(note: this is currently a Data field)*
- Rental From = set to **next month 1st date**
- Rental To = set to **3 months after** (e.g., next month + 2 months end)
- Basic Rent = 10000
- Utility Costs = 2000
- Auto Calculate Total = ✅
- Generate Installments = ✅
- Installment Frequency = Monthly
- Auto Create Future Sales Invoices = ✅
- Save

**Expected:**
- `total_rent` becomes 12000 automatically.
- Installments table is generated:
  - Monthly installments where each installment amount ≈ **12000** (per month)

### 6.3 Submit Rental Contract (auto-create future Sales Invoices)
Click **Submit**.

**Expected:**
- System creates **draft Sales Invoices** for future installments only.
- In installments table:
  - `sales_invoice` gets filled per row
  - status becomes **Invoiced**

### 6.4 Validate each auto-created Sales Invoice
Open any generated **Sales Invoice**.

**Expected:**
- Has 1 item:
  - Item Code = Property’s `service_item` (starts with `ITS-`)
  - Cost Center = Property’s `cost_center` (if Sales Invoice Item supports cost_center in your ERPNext version)
- Posting/Due date = installment date
- If Sales Invoice has custom field:
  - `custom_rental_contract` = your Rental Contract name

### 6.5 Managed-rent accounting flow (Step A + Step B) via Sales Invoice submit
Pick 1 of the generated Sales Invoices, and **Submit** it.

**Expected (Managed property only):**
- Auto-created **Journal Entry** for **Step A**:
  - Dr Bank (default bank / payment account)
  - Cr Client Funds Payable
  - Cost Center = Property cost center
- Auto-created **Journal Entry** for **Step B**:
  - Dr Client Funds Payable (management fee amount)
  - Cr Property Management Fees Earned (income)

If you don’t see these:
- Check **Property Accounting Settings**
- Confirm property is **NOT** owned_by_company
- Confirm Sales Invoice item code starts with `ITS-` and matches property’s `service_item`

### 6.6 Payment Entry flow (and duplication check)
Now create a **Payment Entry (Receive)** against the same submitted Sales Invoice and submit it.

**Expected:**
- Rental Contract installment corresponding to that Sales Invoice should become **Paid** and `payment_entry` link filled (if `custom_rental_contract` exists on Sales Invoice).

**Important check (current behavior):**
- Because hooks exist on both **Sales Invoice submit** and **Payment Entry submit**, you may see **another set** of Step A + Step B Journal Entries created on Payment Entry submit as well.
  - If yes → log as “known issue / needs guard” (duplicate JEs).
  - If no → note what prevented it (e.g., you didn’t submit Sales Invoice, or other config).

Recommendation for real usage (till guard is added):
- Choose **ONE trigger** for Step A/B:
  - Either only Sales Invoice submit, OR only Payment Entry submit (not both).

---

## 7) E2E Test #4 — Owner Payment (Step C)

### 7.1 Create Owner Payment JE from Property
Open: `PM-Managed-Property-1` → click **Pay Owner**
- Owner = `Owner One`
- Amount = 5000 (test)
- Payment Date = today
- Bank Account = your bank account
- Create Payment

**Expected:**
- A **Journal Entry** is created:
  - Dr Client Funds Payable (5000)
  - Cr Bank (5000)
  - Cost Center = property cost center

---

## 8) E2E Test #5 — Utility Bill (from GL + meter readings)

### 8.1 Add meter readings on Property first
Open `PM-Managed-Property-1` → **Meters** table:
- Add Water meter:
  - Meter Type: Water
  - Meter Name: `W-1`
  - Date: last month end
  - Value: 1000
- Add Water meter next reading:
  - Meter Type: Water
  - Meter Name: `W-1`
  - Date: today
  - Value: 1200
- Save

**Expected:**
- Consumption should compute (1200 - 1000 = 200)

### 8.2 Create GL expenses against Property Cost Center (for auto-fetch)
Create a Journal Entry (manual) in ERPNext:
- Posting date within your billing period
- Debit: Utility expense account (e.g., Water Expense) amount 3000 with **cost_center = property cost center**
- Credit: Bank/Cash amount 3000 (same company)
- Submit

Do the same for Gas/Electricity if you want multiple lines.

### 8.3 Create Utility Bill
Go to: **Property Management > Utility Bill > New**
- Property = `PM-Managed-Property-1`
- Billing Period From/To = include your GL entry date(s)
- Save

**Expected:**
- Cost Center auto-populates from property (or on update)
- If no utility_items exist, system may auto-generate items from GL (depending on save/validate)

### 8.4 Fetch Expenses from Transactions (button)
On Utility Bill (saved doc), click:
- **Actions > Fetch Expenses from Transactions**

**Expected:**
- Utility Items table fills with accounts + amounts summed by account, based on GL Entries filtered by:
  - cost center
  - billing date range
  - debit > 0

### 8.5 Fetch Meter Readings (button)
Click:
- **Actions > Fetch Meter Readings**

**Expected:**
- Utility items for meters get meter_name + previous/current readings + consumption populated.

### 8.6 Allocation testing
- Set Allocation Method:
  - **By Consumption**
- Tick **Auto Allocate Costs**
- Save

**Expected:**
- Amounts get redistributed proportionally by consumption (only if consumption exists and allocation pool is non-zero).

**By Surface Area note:**
- Current code shows informational message and keeps 100% allocation to parent (does not create child bills). So amounts may remain unchanged. Treat this as “partial implementation”.

---

## 9) E2E Test #6 — Cancellation cascade (High Risk)

> Ye test sirf sandbox me karein.

### 9.1 Prepare links for cancellation test
Ensure you have:
- Parent Property + Child Property (optional)
- Rental Contract submitted
- Sales Invoice created/submitted
- Payment Entry submitted

### 9.2 Cancel Property
Open Property → click **Cancel**

**Expected cascade:**
- Child properties cancelled (if any)
- Rental contracts cancelled (if submitted)
- Sales Invoices cancelled (if submitted) via:
  - `custom_rental_contract` link OR
  - invoice item contains property’s service item
- Payment Entries cancelled if referencing those invoices

If some docs do not cancel:
- Capture which doc type and why (permissions, dependencies, GL locks etc.)

---

## 10) Quick “Sanity” validations checklist

### Property validations
- Managed property (owned_by_company = 0) without owners → should throw validation error.
- Total surface <= 0 → should throw validation error.
- Negative purchase price / expenses → should throw validation error.
- Management fee % < 0 or > 100 → should throw validation error.

### Rental Contract validations
- rental_to < rental_from → should throw validation error.
- negative rents → should throw validation error.

---

## 11) Reports/Dashboard/Support — current status (testing expectation)

Based on codebase, these parts appear **not fully implemented** (or not present):
- Role-based dashboard metrics (Occupancy, profitability, inflow/outflow charts, due payments, tickets)
- Support issues linked to Property and assigned to Supplier (Issue/Complaint integration)
- Property list filters “Location from Address” (there are city/state fields but no dedicated derived “Location” filter)

So in testing, do not block yourself expecting these screens unless you’ve added them separately.

---

## 12) Optional: Run automated tests (if you want)

There is at least one unit test: Property financial validations.

From your **frappe-bench** folder (not apps folder), you can run:

```bash
bench --site <your-site-name> run-tests --app property_management
```

If you don’t know site name:

```bash
bench list-sites
```

