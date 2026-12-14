# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Facility time zones (brief 0018 part b, #144).

Datetimes are stored in system time, as Frappe does. Stop windows are shown and entered in the facility's own
time zone (TMS Location.time_zone, IANA), so a Chicago dock reads "08:00 CST" wherever the user is.
"""

from datetime import datetime
from functools import lru_cache
from zoneinfo import ZoneInfo, available_timezones

import frappe
from frappe.utils import get_datetime, get_system_timezone


@lru_cache(maxsize=1)
def _zones() -> frozenset:
	return frozenset(available_timezones())


def is_valid(name: str | None) -> bool:
	return bool(name) and name in _zones()


def location_zones(locations) -> dict:
	"""{location: IANA zone} for the given TMS Locations; the system zone when a location has none."""
	ids = [loc for loc in set(locations or []) if loc]
	zones = (
		dict(
			frappe.get_all(
				"TMS Location", filters={"name": ["in", ids]}, fields=["name", "time_zone"], as_list=True
			)
		)
		if ids
		else {}
	)
	system = get_system_timezone()
	return {loc: (zones.get(loc) or system) for loc in ids}


def to_local(value, zone: str) -> datetime | None:
	"""A stored (system-time) datetime as naive local time in `zone`."""
	if not value:
		return None
	system = ZoneInfo(get_system_timezone())
	return get_datetime(value).replace(tzinfo=system).astimezone(ZoneInfo(zone)).replace(tzinfo=None)


class LocalTimeError(ValueError):
	"""A local time that names no single moment: `code` is AMBIGUOUS_TIME or NONEXISTENT_TIME."""

	def __init__(self, code: str):
		super().__init__(code)
		self.code = code


def to_system(value, zone: str) -> datetime | None:
	"""A local time in `zone` as a system-time datetime for storage.

	A value with a UTC offset ("2026-11-01 01:30:00-05:00") is that exact moment. A value without one must name a
	single moment: the repeated hour when daylight saving ends raises AMBIGUOUS_TIME, the skipped hour when it
	starts NONEXISTENT_TIME, rather than silently picking a moment.
	"""
	if not value:
		return None
	system = ZoneInfo(get_system_timezone())
	parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("T", " "))
	if parsed.tzinfo is not None:
		return parsed.astimezone(system).replace(tzinfo=None)
	tz = ZoneInfo(zone)
	first, second = parsed.replace(tzinfo=tz, fold=0), parsed.replace(tzinfo=tz, fold=1)
	if first.utcoffset() != second.utcoffset():
		# Both folds round-trip in a repeated hour; in a skipped hour neither does.
		back = first.astimezone(ZoneInfo("UTC")).astimezone(tz).replace(tzinfo=None)
		raise LocalTimeError("AMBIGUOUS_TIME" if back == parsed else "NONEXISTENT_TIME")
	return first.astimezone(system).replace(tzinfo=None)


def abbreviation(local, zone: str) -> str | None:
	"""The zone's abbreviation at that local time, e.g. CST or CDT; at the current time when there is none."""
	if not local:
		return datetime.now(ZoneInfo(zone)).tzname()
	return get_datetime(local).replace(tzinfo=ZoneInfo(zone)).tzname()


def iso(value) -> str | None:
	return get_datetime(value).strftime("%Y-%m-%d %H:%M:%S") if value else None
