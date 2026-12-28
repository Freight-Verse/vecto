# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Fuel surcharge tools (brief 0041, board 69): the FSC table and the weekly diesel price. Thin."""

import frappe
from frappe.utils import sbool

from vecto.mcp.registry import vecto_tool
from vecto.services import fuel_surcharge


@frappe.whitelist(methods=["GET"])
@vecto_tool(read_only=True)
def get(table: str | None = None) -> dict:
	"""READ: the fuel surcharge now: the active FSC table and its rows, the latest diesel price and the surcharge it
	sets (a percent of linehaul), the last 10 weekly prices, when the next price is due and how many open loads carry
	a fuel surcharge.

	Use to answer "what is the fuel surcharge this week?" or before vecto.api.fuel.save_table or set_price.

	Args:
		table: Optional. An FSC table's name from `tables`, to open it instead of the active one.

	Returns:
		{table: {name, table_name, effective_date, is_active, modified, rows: [{idx, diesel_price_low,
		diesel_price_high, surcharge_rate, current}]} | null, tables: [{name, table_name, is_active, modified}],
		fuel: {table_name, price, price_date, source, percent, row, reason}, prices: [{price_date, price, source}],
		next_update, loads_using, can_edit, can_enter_price}.
	"""
	return fuel_surcharge.get(table=table)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def save_table(
	values: dict | str,
	name: str | None = None,
	activate: bool | str = False,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: add or change a fuel surcharge table, and optionally make it the active one. Account Managers and TMS
	Admins.

	Rows are diesel price bands ($/gal) with a surcharge as a percent of linehaul; bands can't overlap. Only one table
	is active: activating one turns the other off, shown in the preview. Loads already in Billing keep their
	surcharge. Dry run first, then commit with an idempotency_key.

	Args:
		values: {table_name, effective_date, rows: [{diesel_price_low, diesel_price_high, surcharge_rate}]}: rows is
			the full new list.
		name: The table's ID to change; empty to add.
		activate: Make this the active table. Defaults to false.
		modified: The table's modified time as read.
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, table, modified, preview, notes, errors}. Codes: NOT_PERMITTED, RECORD_CHANGED,
		REQUIRED, INVALID_FIELD, INVALID_ROWS, NO_CHANGE, VALIDATION.
	"""
	if isinstance(values, str):
		values = frappe.parse_json(values)
	return fuel_surcharge.save_table(
		name, values or {}, activate=sbool(activate), modified=modified, dry_run=sbool(dry_run)
	)


@frappe.whitelist(methods=["POST"])
@vecto_tool(read_only=False, idempotent=True)
def set_price(
	price_date: str,
	price: float,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: enter the week's diesel price ($/gal), which picks the fuel surcharge row for new quotes and loads.
	Account Managers and TMS Admins. A week already entered is updated.

	Dry run first and show the preview (it names the surcharge the price sets), then commit with an idempotency_key.

	Args:
		price_date: The week's date (YYYY-MM-DD), not in the future.
		price: Diesel price in $ per gallon, e.g. 3.71.
		dry_run: Preview only. Defaults to true.
		idempotency_key: Required when dry_run is false.

	Returns:
		{ok, dry_run, replayed, fuel: {percent, row, reason}, preview, notes, errors}. Codes: NOT_PERMITTED,
		INVALID_VALUE, INVALID_DATE, INVALID_PRICE, NO_CHANGE, VALIDATION.
	"""
	return fuel_surcharge.set_price(price_date, price, dry_run=sbool(dry_run))
