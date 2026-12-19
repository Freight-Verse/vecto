# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""The registry adapter interface (ADR-0005). An adapter turns a regulator's answers into `RegistryCarrier`, in Vecto's
own values, and its failures into `VectoError` codes. Error messages never carry the provider's key."""

import re
from dataclasses import asdict, dataclass, field
from typing import Protocol

from frappe import _

from vecto.exceptions import VectoError

ID_TYPES = ("dot", "mc")


@dataclass
class RegistryCarrier:
	dot_number: str
	legal_name: str | None = None
	dba_name: str | None = None
	mc_number: str | None = None
	phone: str | None = None
	address_line_1: str | None = None
	city: str | None = None
	state: str | None = None
	zip_code: str | None = None
	country: str | None = None
	allowed_to_operate: bool | None = None
	authority_status: str = "Inactive"  # Carrier.authority_status: Active, Inactive
	safety_rating: str = (
		"Not Rated"  # Carrier.safety_rating: Not Rated, Satisfactory, Conditional, Unsatisfactory
	)
	out_of_service: bool = False
	out_of_service_date: str | None = None
	bipd_on_file: float | None = None
	cargo_on_file: float | None = None
	raw: dict = field(default_factory=dict, repr=False)

	def as_dict(self) -> dict:
		values = asdict(self)
		values.pop("raw")
		return values


class Provider(Protocol):
	id_types: tuple[str, ...]

	def lookup(self, id_type: str, value: str) -> list[RegistryCarrier]:
		"""Carriers with this identifier; [] when the registry has none."""
		...


def registry_error(code: str, message: str, hint: str | None = None) -> VectoError:
	return VectoError(code, message, hint)


def normalize(id_type: str, value) -> str:
	"""USDOT or MC number as digits: `MC-123456`, `mc 123456` and `123456` are the same MC."""
	if id_type not in ID_TYPES:
		raise registry_error(
			"INVALID_IDENTIFIER",
			_("Unknown identifier type {0}").format(id_type),
			_("Use dot (USDOT number) or mc (MC number)."),
		)
	text = re.sub(r"^\s*(MC|USDOT|DOT)[\s#:-]*", "", str(value or ""), flags=re.IGNORECASE).strip()
	if not re.fullmatch(r"\d{1,8}", text):
		raise registry_error(
			"INVALID_IDENTIFIER",
			_("{0} isn't a valid {1} number.").format(value or "''", "USDOT" if id_type == "dot" else "MC"),
			_("Enter 1 to 8 digits."),
		)
	return str(int(text))
