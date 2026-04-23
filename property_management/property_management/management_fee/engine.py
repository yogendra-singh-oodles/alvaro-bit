import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate, add_months, get_first_day, get_last_day


def _get_accounting_settings(company: str):
	"""
	Local copy of get_accounting_settings() to avoid circular imports.
	Property Accounting Settings is a Single doctype; we use it only if company matches.
	"""
	try:
		if not frappe.db.exists("Property Accounting Settings", "Property Accounting Settings"):
			return None
		settings = frappe.get_doc("Property Accounting Settings", "Property Accounting Settings")
		return settings if getattr(settings, "company", None) == company else None
	except Exception:
		return None


def get_active_management_contract(property_name: str, posting_date=None):
	"""Return the active submitted Management Contract for a property (if any)."""
	if not property_name or not frappe.db.exists("DocType", "Management Contract"):
		return None

	dt = getdate(posting_date) if posting_date else getdate(nowdate())

	# SQL for "end_date is null/empty OR end_date >= dt"
	name = frappe.db.sql(
		"""
		select name
		from `tabManagement Contract`
		where docstatus = 1
		  and status = 'Active'
		  and property = %(property)s
		  and start_date <= %(dt)s
		  and (end_date is null or end_date = '' or end_date >= %(dt)s)
		order by modified desc
		limit 1
		""",
		{"property": property_name, "dt": dt},
	)
	name = name[0][0] if name else None
	if not name:
		return None
	return frappe.get_doc("Management Contract", name)


def _resolve_rule_value(rule, contract, fieldname, default=None):
	val = getattr(rule, fieldname, None)
	if val is not None and str(val).strip() != "":
		return val
	val = getattr(contract, f"default_{fieldname}", None)
	if val is not None and str(val).strip() != "":
		return val
	return default


def _rule_is_valid_on(rule, posting_date) -> bool:
	dt = getdate(posting_date) if posting_date else getdate(nowdate())
	vf = getattr(rule, "valid_from", None)
	vt = getattr(rule, "valid_to", None)
	if vf and getdate(vf) > dt:
		return False
	if vt and getdate(vt) < dt:
		return False
	return True


def _get_default_settings(company: str):
	return _get_accounting_settings(company)


def _get_party_customer_for_rule(property_doc, invoiced_to: str, rental_contract_doc=None, source_doc=None):
	"""Resolve customer to invoice based on invoiced_to (Tenant/Landlord)."""
	if invoiced_to == "Tenant":
		# Best-effort resolution from source docs
		if source_doc and getattr(source_doc, "doctype", None) == "Sales Invoice":
			return getattr(source_doc, "customer", None)
		if source_doc and getattr(source_doc, "doctype", None) == "Payment Entry":
			for ref in (getattr(source_doc, "references", None) or []):
				if getattr(ref, "reference_doctype", None) == "Sales Invoice" and getattr(ref, "reference_name", None):
					return frappe.db.get_value("Sales Invoice", ref.reference_name, "customer")

		if rental_contract_doc and getattr(rental_contract_doc, "tenant", None):
			tenant = frappe.get_doc("Tenant", rental_contract_doc.tenant)
			return getattr(tenant, "customer", None)
		return None

	# Landlord: use primary owner customer
	if getattr(property_doc, "primary_owner", None):
		owner = frappe.get_doc("Property Owner", property_doc.primary_owner)
		return getattr(owner, "customer", None)
	return None


def _get_owner_allocations(property_doc):
	"""Return list of (owner_name, percent) for multi-owner splits."""
	owners = []
	for row in (getattr(property_doc, "owners", None) or []):
		if not getattr(row, "property_owner", None):
			continue
		owners.append((row.property_owner, flt(getattr(row, "ownership_percentage", 0)) or 0))

	if not owners:
		return []

	# Normalize if percentages not provided
	total = sum(p for _o, p in owners if p > 0)
	if total <= 0:
		each = flt(100.0 / len(owners))
		return [(o, each) for o, _p in owners]

	# Scale to 100 if needed
	return [(o, (p / total) * 100) for o, p in owners]


def _compute_fee_amount(rule, base_amount: float) -> float:
	fee_type = (rule.fee_type or "").strip()
	rate = flt(getattr(rule, "rate_percent", 0))
	fixed = flt(getattr(rule, "fixed_amount", 0))

	if fee_type == "Fixed Monthly Fee":
		fee = fixed
	elif fee_type == "Percentage of Collected Rent":
		fee = (flt(base_amount) * rate) / 100.0
	elif fee_type == "Hybrid (Fixed + %)":
		fee = fixed + (flt(base_amount) * rate) / 100.0
	elif fee_type == "Letting / Onboarding Fee (One-off)":
		# If fixed amount is set, use it; otherwise allow % of base (e.g., 1 month rent)
		fee = fixed if fixed else (flt(base_amount) * rate) / 100.0
	elif fee_type == "Maintenance Management Fee":
		fee = fixed if fixed else (flt(base_amount) * rate) / 100.0
	elif fee_type == "Performance-based Fee":
		# No KPI engine here; treat as manual amount if provided
		fee = fixed
	else:
		fee = 0

	min_fee = flt(getattr(rule, "minimum_fee", 0))
	if min_fee and fee < min_fee:
		fee = min_fee
	return flt(fee)


def _get_vat(rule, company: str):
	vat_rate = flt(getattr(rule, "vat_rate", 0))
	vat_account = getattr(rule, "vat_account", None)

	if vat_rate and not vat_account:
		settings = _get_default_settings(company)
		vat_account = getattr(settings, "management_fee_vat_account", None) if settings else None
	return vat_rate, vat_account


def _dedupe_exists(property_name: str, fee_rule_id: str, trigger_event: str, source_doctype: str, source_name: str, period_start=None, period_end=None):
	if not frappe.db.exists("DocType", "Management Fee Entry"):
		return False

	filters = {
		"property": property_name,
		"fee_rule_id": fee_rule_id,
		"trigger_event": trigger_event,
		"source_doctype": source_doctype,
		"source_name": source_name,
		"docstatus": ("<", 2),
	}
	if period_start:
		filters["period_start"] = period_start
	if period_end:
		filters["period_end"] = period_end
	return bool(frappe.db.exists("Management Fee Entry", filters))


def _create_fee_sales_invoice(
	company: str,
	customer: str,
	property_doc,
	item_code: str,
	fee_amount: float,
	vat_rate: float = 0,
	vat_account: str | None = None,
	posting_date=None,
	remarks: str | None = None,
):
	si = frappe.new_doc("Sales Invoice")
	si.company = company
	si.customer = customer
	si.posting_date = getdate(posting_date) if posting_date else getdate(nowdate())
	si.due_date = si.posting_date
	si.remarks = remarks or ""

	# Item line
	si.append("items", {
		"item_code": item_code,
		"qty": 1,
		"rate": flt(fee_amount),
		"cost_center": getattr(property_doc, "cost_center", None),
	})

	# VAT
	if vat_rate and vat_account:
		si.append("taxes", {
			"charge_type": "On Net Total",
			"account_head": vat_account,
			"description": _("VAT on Management Fee"),
			"rate": flt(vat_rate),
		})

	si.insert(ignore_permissions=True)
	si.submit()
	return si.name


def _create_fee_journal_entry_from_client_funds(
	company: str,
	property_doc,
	fee_amount: float,
	client_funds_payable_account: str,
	fees_income_account: str,
	vat_rate: float = 0,
	vat_account: str | None = None,
	posting_date=None,
	remarks: str | None = None,
):
	"""
	Create JE to recognize management fee by deducting from Client Funds Payable.

	Dr Client Funds Payable (gross)
	  Cr Fees Income (net)
	  Cr VAT Payable (vat)
	"""
	from property_management.property_management.accounting.rent_collection import _apply_dimensions_to_je_account_row

	posting_dt = getdate(posting_date) if posting_date else getdate(nowdate())
	fee_amount = flt(fee_amount)
	vat_amount = flt(fee_amount) * flt(vat_rate) / 100.0 if vat_rate else 0
	gross = fee_amount + vat_amount

	je = frappe.new_doc("Journal Entry")
	je.posting_date = posting_dt
	je.company = company
	je.voucher_type = "Journal Entry"
	je.user_remark = remarks or "Management Fee"

	# Debit: Client Funds Payable (reduces liability)
	debit_row = {
		"account": client_funds_payable_account,
		"debit_in_account_currency": gross,
		"cost_center": getattr(property_doc, "cost_center", None),
	}
	je.append("accounts", _apply_dimensions_to_je_account_row(debit_row, property_doc))

	# Credit: Fees income (net)
	credit_income = {
		"account": fees_income_account,
		"credit_in_account_currency": fee_amount,
		"cost_center": getattr(property_doc, "cost_center", None),
	}
	je.append("accounts", _apply_dimensions_to_je_account_row(credit_income, property_doc))

	# Credit: VAT payable
	if vat_amount and vat_account:
		credit_vat = {
			"account": vat_account,
			"credit_in_account_currency": vat_amount,
			"cost_center": getattr(property_doc, "cost_center", None),
		}
		je.append("accounts", _apply_dimensions_to_je_account_row(credit_vat, property_doc))

	je.save(ignore_permissions=True)
	je.submit()
	return je.name, vat_amount


def apply_fees_on_rent_collected(property_doc, company: str, rent_amount: float, source_doc):
	"""
	Called when rent is collected (i.e., money received).
	Applies "On Rent Collected" rules; defaults to the legacy Property.management_fee_percentage if no rules exist.
	"""
	posting_date = getattr(source_doc, "posting_date", None) or nowdate()

	contract = get_active_management_contract(property_doc.name, posting_date=posting_date)
	rules = []
	if contract:
		for r in (contract.fee_rules or []):
			if not getattr(r, "enabled", 1):
				continue
			if r.trigger_event != "On Rent Collected":
				continue
			if not _rule_is_valid_on(r, posting_date):
				continue
			rules.append(r)

	# Fallback: legacy behavior if no rules configured
	if not rules:
		rate = flt(getattr(property_doc, "management_fee_percentage", 0))
		if rate <= 0:
			return []

		class _PseudoRule:
			fee_type = "Percentage of Collected Rent"
			trigger_event = "On Rent Collected"
			invoiced_to = "Landlord"
			posting_method = "Journal Entry"
			rate_percent = rate
			fixed_amount = 0
			minimum_fee = 0
			item = None
			vat_rate = 0
			vat_account = None
			valid_from = None
			valid_to = None

		rules = [_PseudoRule()]

	entries = []
	for rule in rules:
		fee_rule_id = getattr(rule, "name", None) or "legacy"
		trigger_event = "On Rent Collected"

		# Dedupe
		if _dedupe_exists(
			property_name=property_doc.name,
			fee_rule_id=fee_rule_id,
			trigger_event=trigger_event,
			source_doctype=source_doc.doctype,
			source_name=source_doc.name,
		):
			continue

		invoiced_to = _resolve_rule_value(rule, contract, "invoiced_to", default="Landlord") if contract else "Landlord"
		posting_method = _resolve_rule_value(rule, contract, "posting_method", default="Journal Entry") if contract else "Journal Entry"
		fee_amount = _compute_fee_amount(rule, base_amount=rent_amount)
		if fee_amount <= 0:
			continue

		vat_rate, vat_account = _get_vat(rule, company=company)

		# Create Management Fee Entry first (draft), then post and update refs
		entry = frappe.new_doc("Management Fee Entry")
		entry.company = company
		entry.property = property_doc.name
		entry.management_contract = contract.name if contract else None
		entry.fee_rule_id = fee_rule_id
		entry.fee_type = getattr(rule, "fee_type", None) or "Legacy"
		entry.trigger_event = trigger_event
		entry.posting_method = posting_method
		entry.invoiced_to = invoiced_to
		entry.source_doctype = source_doc.doctype
		entry.source_name = source_doc.name
		entry.base_amount = flt(rent_amount)
		entry.fee_amount = flt(fee_amount)
		entry.vat_rate = flt(vat_rate) if vat_rate else 0
		entry.currency = frappe.get_cached_value("Company", company, "default_currency")

		# Determine customer (for Sales Invoice posting)
		customer = None
		if posting_method == "Sales Invoice":
			customer = _get_party_customer_for_rule(property_doc, invoiced_to=invoiced_to, source_doc=source_doc)
			entry.party_customer = customer

		entry.insert(ignore_permissions=True)
		entry.submit()

		remarks = f"Management Fee - Property: {property_doc.name}, Source: {source_doc.doctype} {source_doc.name}"

		if posting_method == "Journal Entry":
			settings = _get_accounting_settings(company)

			if not settings or not getattr(settings, "client_funds_payable_account", None) or not getattr(settings, "property_management_fees_account", None):
				frappe.throw(_("Property Accounting Settings missing Client Funds Payable or Property Management Fees Account for company {0}").format(company))

			je_name, vat_amount = _create_fee_journal_entry_from_client_funds(
				company=company,
				property_doc=property_doc,
				fee_amount=fee_amount,
				client_funds_payable_account=settings.client_funds_payable_account,
				fees_income_account=settings.property_management_fees_account,
				vat_rate=vat_rate,
				vat_account=vat_account,
				posting_date=posting_date,
				remarks=remarks,
			)
			entry.db_set("journal_entry", je_name)
			entry.db_set("vat_amount", vat_amount)

		elif posting_method == "Sales Invoice":
			settings = _get_default_settings(company)
			item_code = getattr(rule, "item", None) or (getattr(settings, "management_fee_item", None) if settings else None)
			if not customer:
				frappe.throw(_("Customer not found for {0} invoicing. Please link Customer on Tenant/Owner.").format(invoiced_to))
			if not item_code:
				frappe.throw(_("Management Fee Item not set. Please set it in Property Accounting Settings or Fee Rule."))

			# Multi-owner allocation for landlord: split across owners
			if invoiced_to == "Landlord":
				allocs = _get_owner_allocations(property_doc)
				if allocs and len(allocs) > 1:
					created = []
					for owner_name, pct in allocs:
						owner = frappe.get_doc("Property Owner", owner_name)
						owner_customer = getattr(owner, "customer", None)
						if not owner_customer:
							frappe.throw(_("Customer not linked for Property Owner {0}. Open the owner and save to auto-create Customer.").format(owner_name))
						sub_fee = flt(fee_amount) * flt(pct) / 100.0
						sub_remarks = remarks + f", Owner: {owner_name} ({pct:.2f}%)"
						si_name = _create_fee_sales_invoice(
							company=company,
							customer=owner_customer,
							property_doc=property_doc,
							item_code=item_code,
							fee_amount=sub_fee,
							vat_rate=vat_rate,
							vat_account=vat_account,
							posting_date=posting_date,
							remarks=sub_remarks,
						)
						created.append(si_name)
					# store the first invoice as reference
					entry.db_set("sales_invoice", created[0])
					entry.db_set("notes", (entry.notes or "") + f"\nSplit invoices: {', '.join(created)}")
				else:
					si_name = _create_fee_sales_invoice(
						company=company,
						customer=customer,
						property_doc=property_doc,
						item_code=item_code,
						fee_amount=fee_amount,
						vat_rate=vat_rate,
						vat_account=vat_account,
						posting_date=posting_date,
						remarks=remarks,
					)
					entry.db_set("sales_invoice", si_name)
			else:
				si_name = _create_fee_sales_invoice(
					company=company,
					customer=customer,
					property_doc=property_doc,
					item_code=item_code,
					fee_amount=fee_amount,
					vat_rate=vat_rate,
					vat_account=vat_account,
					posting_date=posting_date,
					remarks=remarks,
				)
				entry.db_set("sales_invoice", si_name)

		entries.append(entry.name)

	return entries


def get_previous_month_period(posting_date=None):
	dt = getdate(posting_date) if posting_date else getdate(nowdate())
	prev_month = add_months(dt, -1)
	return get_first_day(prev_month), get_last_day(prev_month)


def get_collected_rent_total_for_period(company: str, property_doc, period_start, period_end, client_funds_payable_account: str):
	"""Compute collected rent total from the rent-collection JEs created by this app."""
	res = frappe.db.sql(
		"""
		select sum(jea.credit_in_account_currency)
		from `tabJournal Entry Account` jea
		inner join `tabJournal Entry` je on je.name = jea.parent
		where je.docstatus = 1
		  and je.company = %(company)s
		  and je.posting_date between %(from)s and %(to)s
		  and jea.account = %(account)s
		  and ifnull(jea.cost_center, '') = ifnull(%(cc)s, '')
		  and je.user_remark like %(remark_prefix)s
		""",
		{
			"company": company,
			"from": period_start,
			"to": period_end,
			"account": client_funds_payable_account,
			"cc": getattr(property_doc, "cost_center", None),
			"remark_prefix": f"Rent Collection - Property: {property_doc.name}%",
		},
	)[0][0]
	return flt(res) or 0


def generate_monthly_scheduled_fees(posting_date=None):
	"""
	Run monthly (scheduler) to generate:
	- Fixed Monthly Fee
	- Hybrid (Fixed + %) (computed on previous month's collected rent)
	"""
	if not frappe.db.exists("DocType", "Management Contract"):
		return

	posting_date = getdate(posting_date) if posting_date else getdate(nowdate())
	period_start, period_end = get_previous_month_period(posting_date)

	contracts = frappe.get_all(
		"Management Contract",
		filters={"docstatus": 1, "status": "Active"},
		fields=["name", "company", "property"],
	)

	created = []
	for c in contracts:
		contract = frappe.get_doc("Management Contract", c.name)
		try:
			property_doc = frappe.get_doc("Property", contract.property)
		except Exception:
			continue

		# Skip company-owned properties (no management fees)
		if getattr(property_doc, "owned_by_company", 0):
			continue

		for rule in contract.fee_rules or []:
			if not getattr(rule, "enabled", 1):
				continue
			if rule.trigger_event != "Monthly Scheduled":
				continue
			if not _rule_is_valid_on(rule, posting_date):
				continue

			fee_rule_id = getattr(rule, "name", None) or "rule"
			trigger_event = "Monthly Scheduled"

			source_doctype = "Scheduler"
			source_name = f"{posting_date.isoformat()}"

			if _dedupe_exists(
				property_name=property_doc.name,
				fee_rule_id=fee_rule_id,
				trigger_event=trigger_event,
				source_doctype=source_doctype,
				source_name=source_name,
				period_start=period_start,
				period_end=period_end,
			):
				continue

			invoiced_to = _resolve_rule_value(rule, contract, "invoiced_to", default=contract.default_invoiced_to)
			posting_method = _resolve_rule_value(rule, contract, "posting_method", default=contract.default_posting_method)

			# For hybrid, base is previous month's collected rent; for fixed monthly base can be 0
			base_amount = 0
			if rule.fee_type in ("Hybrid (Fixed + %)", "Percentage of Collected Rent"):
				settings = _get_accounting_settings(contract.company)
				if not settings or not getattr(settings, "client_funds_payable_account", None):
					continue
				base_amount = get_collected_rent_total_for_period(
					company=contract.company,
					property_doc=property_doc,
					period_start=period_start,
					period_end=period_end,
					client_funds_payable_account=settings.client_funds_payable_account,
				)

			fee_amount = _compute_fee_amount(rule, base_amount=base_amount)
			if fee_amount <= 0:
				continue

			vat_rate, vat_account = _get_vat(rule, company=contract.company)

			entry = frappe.new_doc("Management Fee Entry")
			entry.company = contract.company
			entry.property = property_doc.name
			entry.management_contract = contract.name
			entry.fee_rule_id = fee_rule_id
			entry.fee_type = rule.fee_type
			entry.trigger_event = trigger_event
			entry.posting_method = posting_method
			entry.invoiced_to = invoiced_to
			entry.source_doctype = source_doctype
			entry.source_name = source_name
			entry.period_start = period_start
			entry.period_end = period_end
			entry.base_amount = flt(base_amount)
			entry.fee_amount = flt(fee_amount)
			entry.vat_rate = flt(vat_rate) if vat_rate else 0
			entry.currency = frappe.get_cached_value("Company", contract.company, "default_currency")

			# Resolve customer if invoicing
			customer = None
			if posting_method == "Sales Invoice":
				customer = _get_party_customer_for_rule(property_doc, invoiced_to=invoiced_to)
				entry.party_customer = customer

			entry.insert(ignore_permissions=True)
			entry.submit()

			remarks = f"Management Fee ({trigger_event}) - Property: {property_doc.name}, Period: {period_start} to {period_end}"

			if posting_method == "Sales Invoice":
				settings = _get_default_settings(contract.company)
				item_code = getattr(rule, "item", None) or (getattr(settings, "management_fee_item", None) if settings else None)
				if not customer:
					frappe.throw(_("Customer not found for {0} invoicing. Please link Customer on Tenant/Owner.").format(invoiced_to))
				if not item_code:
					frappe.throw(_("Management Fee Item not set. Please set it in Property Accounting Settings or Fee Rule."))

				si_name = _create_fee_sales_invoice(
					company=contract.company,
					customer=customer,
					property_doc=property_doc,
					item_code=item_code,
					fee_amount=fee_amount,
					vat_rate=vat_rate,
					vat_account=vat_account,
					posting_date=posting_date,
					remarks=remarks,
				)
				entry.db_set("sales_invoice", si_name)

			else:
				# Monthly scheduled JE posting is ambiguous without AR; enforce invoice
				entry.db_set("notes", (entry.notes or "") + "\nPosting Method 'Journal Entry' not supported for Monthly Scheduled. Use Sales Invoice.")

			created.append(entry.name)

	return created


def apply_fees_on_contract_start(contract_doc):
	"""Apply one-off letting/onboarding fees on Rental Contract submit."""
	try:
		property_doc = frappe.get_doc("Property", contract_doc.property)
	except Exception:
		return []

	company = getattr(property_doc, "company", None)
	if not company:
		return []

	posting_date = getattr(contract_doc, "rental_from", None) or nowdate()
	mgt_contract = get_active_management_contract(property_doc.name, posting_date=posting_date)
	if not mgt_contract:
		return []

	created = []
	for rule in mgt_contract.fee_rules or []:
		if not getattr(rule, "enabled", 1):
			continue
		if rule.trigger_event != "On Contract Start":
			continue
		if not _rule_is_valid_on(rule, posting_date):
			continue

		fee_rule_id = getattr(rule, "name", None) or "rule"
		if _dedupe_exists(property_doc.name, fee_rule_id, "On Contract Start", contract_doc.doctype, contract_doc.name):
			continue

		invoiced_to = _resolve_rule_value(rule, mgt_contract, "invoiced_to", default=mgt_contract.default_invoiced_to)
		posting_method = _resolve_rule_value(rule, mgt_contract, "posting_method", default="Sales Invoice")
		# letting fee often based on 1 month rent; use contract total_rent as base
		base_amount = flt(getattr(contract_doc, "total_rent", 0))
		fee_amount = _compute_fee_amount(rule, base_amount=base_amount)
		if fee_amount <= 0:
			continue

		vat_rate, vat_account = _get_vat(rule, company=company)

		entry = frappe.new_doc("Management Fee Entry")
		entry.company = company
		entry.property = property_doc.name
		entry.management_contract = mgt_contract.name
		entry.fee_rule_id = fee_rule_id
		entry.fee_type = rule.fee_type
		entry.trigger_event = "On Contract Start"
		entry.posting_method = posting_method
		entry.invoiced_to = invoiced_to
		entry.source_doctype = contract_doc.doctype
		entry.source_name = contract_doc.name
		entry.base_amount = base_amount
		entry.fee_amount = fee_amount
		entry.vat_rate = vat_rate
		entry.currency = frappe.get_cached_value("Company", company, "default_currency")

		customer = None
		if posting_method == "Sales Invoice":
			customer = _get_party_customer_for_rule(property_doc, invoiced_to=invoiced_to, rental_contract_doc=contract_doc)
			entry.party_customer = customer

		entry.insert(ignore_permissions=True)
		entry.submit()

		remarks = f"Letting/Onboarding Fee - Property: {property_doc.name}, Rental Contract: {contract_doc.name}"
		if posting_method == "Sales Invoice":
			settings = _get_default_settings(company)
			item_code = getattr(rule, "item", None) or (getattr(settings, "management_fee_item", None) if settings else None)
			if not customer:
				frappe.throw(_("Customer not found for {0} invoicing. Please link Customer on Tenant/Owner.").format(invoiced_to))
			if not item_code:
				frappe.throw(_("Management Fee Item not set. Please set it in Property Accounting Settings or Fee Rule."))
			si_name = _create_fee_sales_invoice(
				company=company,
				customer=customer,
				property_doc=property_doc,
				item_code=item_code,
				fee_amount=fee_amount,
				vat_rate=vat_rate,
				vat_account=vat_account,
				posting_date=posting_date,
				remarks=remarks,
			)
			entry.db_set("sales_invoice", si_name)
		else:
			entry.db_set("notes", (entry.notes or "") + "\nPosting Method 'Journal Entry' not supported for Contract Start. Use Sales Invoice.")

		created.append(entry.name)

	return created


def apply_fees_on_purchase_invoice(purchase_invoice_doc):
	"""
	Apply maintenance management fee rules when a vendor bill is submitted.

	Heuristic to link vendor bill -> Property:
	- Uses Purchase Invoice Item.cost_center to find matching Property.cost_center.
	- Allocates base amount per property as sum of net amounts for matching items.
	"""
	if purchase_invoice_doc.docstatus != 1:
		return []

	# Build base per cost_center
	cc_to_amount = {}
	for it in (purchase_invoice_doc.items or []):
		cc = getattr(it, "cost_center", None)
		if not cc:
			continue
		amt = flt(getattr(it, "base_net_amount", 0)) or flt(getattr(it, "net_amount", 0)) or flt(getattr(it, "amount", 0))
		if amt <= 0:
			continue
		cc_to_amount[cc] = flt(cc_to_amount.get(cc, 0)) + amt

	if not cc_to_amount:
		return []

	created = []
	for cost_center, base_amount in cc_to_amount.items():
		prop_name = frappe.db.get_value("Property", {"cost_center": cost_center}, "name")
		if not prop_name:
			continue
		property_doc = frappe.get_doc("Property", prop_name)
		if getattr(property_doc, "owned_by_company", 0):
			continue

		company = purchase_invoice_doc.company or getattr(property_doc, "company", None)
		if not company:
			continue

		posting_date = getattr(purchase_invoice_doc, "posting_date", None) or nowdate()
		mgt_contract = get_active_management_contract(property_doc.name, posting_date=posting_date)
		if not mgt_contract:
			continue

		for rule in mgt_contract.fee_rules or []:
			if not getattr(rule, "enabled", 1):
				continue
			if rule.trigger_event != "On Maintenance Vendor Bill":
				continue
			if not _rule_is_valid_on(rule, posting_date):
				continue

			fee_rule_id = getattr(rule, "name", None) or "rule"
			if _dedupe_exists(property_doc.name, fee_rule_id, "On Maintenance Vendor Bill", purchase_invoice_doc.doctype, purchase_invoice_doc.name):
				continue

			invoiced_to = _resolve_rule_value(rule, mgt_contract, "invoiced_to", default=mgt_contract.default_invoiced_to)
			posting_method = _resolve_rule_value(rule, mgt_contract, "posting_method", default="Sales Invoice")

			fee_amount = _compute_fee_amount(rule, base_amount=base_amount)
			if fee_amount <= 0:
				continue

			vat_rate, vat_account = _get_vat(rule, company=company)

			entry = frappe.new_doc("Management Fee Entry")
			entry.company = company
			entry.property = property_doc.name
			entry.management_contract = mgt_contract.name
			entry.fee_rule_id = fee_rule_id
			entry.fee_type = rule.fee_type
			entry.trigger_event = "On Maintenance Vendor Bill"
			entry.posting_method = posting_method
			entry.invoiced_to = invoiced_to
			entry.source_doctype = purchase_invoice_doc.doctype
			entry.source_name = purchase_invoice_doc.name
			entry.base_amount = flt(base_amount)
			entry.fee_amount = flt(fee_amount)
			entry.vat_rate = flt(vat_rate) if vat_rate else 0
			entry.currency = frappe.get_cached_value("Company", company, "default_currency")

			customer = None
			if posting_method == "Sales Invoice":
				customer = _get_party_customer_for_rule(property_doc, invoiced_to=invoiced_to)
				entry.party_customer = customer

			entry.insert(ignore_permissions=True)
			entry.submit()

			remarks = f"Maintenance Management Fee - Property: {property_doc.name}, Vendor Bill: {purchase_invoice_doc.name}"

			if posting_method == "Sales Invoice":
				settings = _get_default_settings(company)
				item_code = getattr(rule, "item", None) or (getattr(settings, "management_fee_item", None) if settings else None)
				if not customer:
					frappe.throw(_("Customer not found for {0} invoicing. Please link Customer on Tenant/Owner.").format(invoiced_to))
				if not item_code:
					frappe.throw(_("Management Fee Item not set. Please set it in Property Accounting Settings or Fee Rule."))
				si_name = _create_fee_sales_invoice(
					company=company,
					customer=customer,
					property_doc=property_doc,
					item_code=item_code,
					fee_amount=fee_amount,
					vat_rate=vat_rate,
					vat_account=vat_account,
					posting_date=posting_date,
					remarks=remarks,
				)
				entry.db_set("sales_invoice", si_name)
			else:
				entry.db_set("notes", (entry.notes or "") + "\nPosting Method 'Journal Entry' not supported for Maintenance Vendor Bill. Use Sales Invoice.")

			created.append(entry.name)

	return created

