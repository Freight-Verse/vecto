# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Report tools (brief 0043): margin, carrier scorecards, on-time and receivables aging. Thin: the rules are in
vecto.services.reports. Margin, carrier scorecards and on-time are for Account Managers, Dispatchers, TMS Finance,
TMS Admins and System Managers; receivables aging for the last three."""

import frappe

from vecto.mcp.registry import vecto_tool
from vecto.services import reports


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def margin(
	period: str | None = None,
	date_from: str | None = None,
	date_to: str | None = None,
	currency: str | None = None,
) -> dict:
	"""READ: revenue, margin and loads for delivered loads in a date range (by delivery date), with the top customers
	by margin and the top lanes by loads.

	Use it for "what did we make last quarter?", "which customers bring the most margin?" or "our busiest lanes".
	For Account Managers, Dispatchers, TMS Finance, TMS Admins and System Managers (also carriers and on_time).
	Counts only the loads the user may read, in one currency (default the company's); loads in other currencies are
	counted in left_out, never converted. Cancelled and draft loads never count.

	Args:
		period: 30d, 90d (default), year (1 January to today) or custom.
		date_from: First day (YYYY-MM-DD) for custom.
		date_to: Last day (YYYY-MM-DD) for custom; at most two years after date_from.
		currency: Currency code; defaults to the company's.

	Returns:
		{range: {from, to, period, basis}, currency, currencies: [{currency, count}], left_out: {count,
		currencies}, kpis: {revenue, margin, margin_pct, loads, margin_per_load}, customers: [{shipper, title, loads,
		revenue, margin, margin_pct}] (top 10), lanes: [{origin, destination, loads, revenue, margin, margin_pct}]
		(top 10)}. Errors: INVALID_RANGE.
	"""
	return reports.margin(period, date_from, date_to, currency)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def carriers(
	period: str | None = None,
	date_from: str | None = None,
	date_to: str | None = None,
	currency: str | None = None,
) -> dict:
	"""READ: carrier scorecards for a date range: per carrier with at least 5 delivered loads, on-time pickup and
	delivery, tender acceptance, check calls on time, cost per mile and a grade (excellent, good, watch, poor from
	on-time delivery against the Settings limits).

	Use it to compare carriers or answer "how reliable is this carrier?". Each share is {pct, n}; pct is null when
	n is 0. On time means arrived by the window end plus the On-Time Grace setting. Check calls is the share of
	in-transit time covered by check calls no further apart than Check Calls Every (n = loads measured). Tender
	acceptance counts accepted out of answered offers on loads the user may read. Cost per mile counts only loads
	with miles entered.

	Args:
		period: 30d, 90d (default), year (1 January to today) or custom.
		date_from: First day (YYYY-MM-DD) for custom.
		date_to: Last day (YYYY-MM-DD) for custom; at most two years after date_from.
		currency: Currency code for cost per mile; defaults to the company's.

	Returns:
		{range, currency, currencies, left_out, kpis: {carriers_used, on_time_delivery, tender_acceptance},
		min_loads, limits: {excellent, good, watch}, carriers: [{carrier, title, loads, on_time_pickup,
		on_time_delivery, tender_acceptance, check_calls, cost_per_mile, grade}]}. Errors: INVALID_RANGE.
	"""
	return reports.carriers(period, date_from, date_to, currency)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def on_time(
	period: str | None = None,
	date_from: str | None = None,
	date_to: str | None = None,
	currency: str | None = None,
) -> dict:
	"""READ: on-time performance for delivered loads in a date range: on-time pickup and delivery, late loads, the
	average delay of late stops, on-time delivery by week (by month for ranges past 26 weeks) and late deliveries by
	cause.

	Use it for "are we on time?" or "why are deliveries late?". The cause is the category of the reason picked when
	the load's exception was resolved (Carrier, Shipper, Receiver, Weather, Internal, Other), else "No Reason". Stops
	without an arrival time aren't counted. Counts the loads in one currency (default the company's), like the other
	reports, so its figures agree with the scorecards; the rest are counted in left_out.

	Args:
		period: 30d, 90d (default), year (1 January to today) or custom.
		date_from: First day (YYYY-MM-DD) for custom.
		date_to: Last day (YYYY-MM-DD) for custom; at most two years after date_from.
		currency: Currency code; defaults to the company's.

	Returns:
		{range, currency, currencies, left_out, grace_minutes, kpis: {on_time_pickup: {pct, n}, on_time_delivery: {pct, n}, late_loads,
		average_delay_minutes}, by: week|month, series: [{start, pct, n}], causes: [{category, count}]}.
		Errors: INVALID_RANGE.
	"""
	return reports.on_time(period, date_from, date_to, currency)


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def aging(
	period: str | None = None,
	date_from: str | None = None,
	date_to: str | None = None,
	currency: str | None = None,
) -> dict:
	"""READ: receivables aging from ERPNext, as of now: open Sales Invoices of the default company by days past due
	(current, 1-30, 31-60, 61-90, over 90), overdue, over 60 days, by customer (top 10, then Others), and Days to
	Pay over invoices fully paid in the date range. TMS Finance, TMS Admins and System Managers only.

	Use it for "who owes us money?" or "how much is overdue?". One currency, the receivable account's (ERPNext keeps
	the outstanding amount in it), default the company's; invoices in other currencies are counted in left_out.

	Args:
		period: Range for Days to Pay: 30d, 90d (default), year or custom.
		date_from: First day (YYYY-MM-DD) for custom.
		date_to: Last day (YYYY-MM-DD) for custom.
		currency: Currency code; defaults to the company's.

	Returns:
		{range, as_of, company, currency, currencies, left_out, kpis: {open, overdue, overdue_pct, days_to_pay,
		over_60, over_60_invoices}, buckets: [{bucket, amount}], customers: [{customer, title, current, 1_30, 31_60,
		61_90, over_90, over_60, total}]}; over_60 is 61_90 plus over_90. Invoices posted for a later date aren't counted. Errors: INVALID_RANGE,
		NO_COMPANY (no no billing company in TMS Settings or ERPNext: never a sum over several); PermissionError for other roles.
	"""
	return reports.aging(period, date_from, date_to, currency)
