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


def to_system(value, zone: str) -> datetime | None:
	"""A naive local time in `zone` as a system-time datetime for storage."""
	if not value:
		return None
	system = ZoneInfo(get_system_timezone())
	return get_datetime(value).replace(tzinfo=ZoneInfo(zone)).astimezone(system).replace(tzinfo=None)


def abbreviation(local, zone: str) -> str | None:
	"""The zone's abbreviation at that local time, e.g. CST or CDT; at the current time when there is none."""
	if not local:
		return datetime.now(ZoneInfo(zone)).tzname()
	return get_datetime(local).replace(tzinfo=ZoneInfo(zone)).tzname()


def iso(value) -> str | None:
	return get_datetime(value).strftime("%Y-%m-%d %H:%M:%S") if value else None
