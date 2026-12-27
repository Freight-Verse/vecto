# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Margin bands (brief 0033): Low, Fair or Good by margin percent of the sell rate, computed when read, never stored.

The limits are TMS Settings `margin_low_below` and `margin_good_from` (defaults 10 and 15). Bands only inform; nothing
is refused because of one. Band names are fixed words; the limits are the configurable part.
"""

import frappe
from frappe import _
from frappe.utils import flt

LOW_DEFAULT, GOOD_DEFAULT = 10.0, 15.0
BANDS = ("low", "fair", "good")


def limits() -> tuple[float, float]:
	"""(low_below, good_from); defaults when never saved (a stored 0 is a real choice)."""
	stored = frappe.db.get_singles_dict("TMS Settings")
	low = stored.get("margin_low_below")
	good = stored.get("margin_good_from")
	return (
		LOW_DEFAULT if low in (None, "") else flt(low),
		GOOD_DEFAULT if good in (None, "") else flt(good),
	)


def band(margin, sell, bounds: tuple[float, float] | None = None) -> str | None:
	"""low, fair or good for a margin amount on a sell total; None without a sell total. The margin is compared with
	each limit as an amount, never as a rounded percent, so a preview and the load agree at the edges. Pass `bounds`
	(from `limits`) when banding many values."""
	if flt(sell) <= 0 or margin is None:
		return None
	low, good = bounds or limits()
	# Compare amounts, not a divided percent: 0.70 on 7.00 is exactly 10%, which float division puts at 9.999….
	scaled, sell = flt(margin) * 100, flt(sell)
	if flt(scaled, 6) < flt(low * sell, 6):
		return "low"
	return "good" if flt(scaled, 6) >= flt(good * sell, 6) else "fair"


def validate_limits(doc) -> None:
	"""TMS Settings validate: the Low limit can't be above the Good one."""
	if doc.margin_low_below is None or doc.margin_good_from is None:
		return
	if flt(doc.margin_low_below) > flt(doc.margin_good_from):
		frappe.throw(
			_("Low Margin Below can't be higher than Good Margin From."), title="INVALID_MARGIN_BANDS"
		)
