# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""X12 reading and writing (brief 0047): no Frappe, no database, so each part is tested on plain text.

An interchange is ISA … IEA holding functional groups (GS … GE), each holding transaction sets (ST … SE). The
element separator, component separator and segment terminator are read from the fixed-width ISA segment, so any
partner's delimiters work. The per-set modules (s204, s990, s214, s210, s997) map segments to fields.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

ISA_LENGTH = 106  # ISA is fixed width: 105 characters and the segment terminator
FUNCTIONAL_IDS = {"204": "SM", "990": "GF", "214": "QM", "210": "IM", "997": "FA"}
VERSION = "004010"


@dataclass
class Segment:
	position: int  # 1-based position in the interchange, ISA being 1
	tag: str
	elements: list[str]  # elements[0] is the tag, so elements[1] is TAG-01

	def get(self, index: int) -> str:
		return self.elements[index].strip() if index < len(self.elements) else ""


@dataclass
class Transaction:
	st: Segment
	se: Segment | None
	segments: list[Segment]  # between ST and SE, both left out

	@property
	def set_id(self) -> str:
		return self.st.get(1)

	@property
	def control(self) -> str:
		return self.st.get(2)


@dataclass
class Group:
	gs: Segment
	ge: Segment | None
	transactions: list[Transaction] = field(default_factory=list)

	@property
	def control(self) -> str:
		return self.gs.get(6)


@dataclass
class Interchange:
	isa: Segment
	iea: Segment | None
	groups: list[Group]
	element_sep: str
	component_sep: str
	terminator: str
	errors: list[dict] = field(default_factory=list)  # {code, message, position}

	@property
	def sender(self) -> tuple[str, str]:
		return self.isa.get(5), self.isa.get(6)

	@property
	def receiver(self) -> tuple[str, str]:
		return self.isa.get(7), self.isa.get(8)

	@property
	def control(self) -> str:
		return self.isa.get(13)


class X12Error(ValueError):
	"""The text can't be read as X12 at all (no usable ISA)."""


def _error(errors: list, code: str, message: str, position: int | None = None) -> None:
	errors.append({"code": code, "message": message, "position": position})


def _count_is(value: str, count: int) -> bool:
	"""SE01, GE01 and IEA01 are numbers: 000032 is 32."""
	value = (value or "").strip()
	return value.isdigit() and int(value) == count


def parse(raw: str) -> Interchange:
	"""Split an interchange into segments and check its envelope. Structural problems (counts, control numbers, a
	missing trailer) are listed in `errors`; only text with no readable ISA raises X12Error."""
	text = (raw or "").lstrip("﻿ \t\r\n")
	if not text.startswith("ISA") or len(text) < ISA_LENGTH:
		raise X12Error("The text doesn't start with a complete ISA segment.")
	element_sep = text[3]
	terminator = text[ISA_LENGTH - 1]
	component_sep = text[ISA_LENGTH - 2]
	if element_sep.isalnum() or terminator.isalnum() or element_sep == terminator:
		raise X12Error("The ISA segment's delimiters can't be read.")
	parts = [p.strip("\r\n") for p in text.split(terminator)]
	segments = [
		Segment(i + 1, p.split(element_sep)[0].strip(), p.split(element_sep))
		for i, p in enumerate(x for x in parts if x.strip())
	]
	isa = segments[0]
	if len(isa.elements) != 17:
		raise X12Error("The ISA segment must have 16 elements.")
	errors: list[dict] = []
	groups: list[Group] = []
	iea = None
	group: Group | None = None
	tx: Transaction | None = None
	for seg in segments[1:]:
		if iea:
			_error(errors, "AFTER_IEA", "Segments follow the IEA trailer.", seg.position)
			break
		if seg.tag == "GS":
			if group and not group.ge:
				_error(errors, "MISSING_GE", "A group has no GE trailer.", seg.position)
			group = Group(seg, None)
			groups.append(group)
		elif seg.tag == "GE":
			if not group or group.ge:
				_error(errors, "STRAY_GE", "GE without its GS.", seg.position)
				continue
			if tx and not tx.se:
				_error(errors, "MISSING_SE", "A transaction set has no SE trailer.", seg.position)
				tx = None
			group.ge = seg
		elif seg.tag == "IEA":
			iea = seg
		elif seg.tag == "ST":
			if not group or group.ge:
				_error(errors, "STRAY_ST", "ST outside a functional group.", seg.position)
				continue
			if tx and not tx.se:
				_error(errors, "MISSING_SE", "A transaction set has no SE trailer.", seg.position)
			tx = Transaction(seg, None, [])
			group.transactions.append(tx)
		elif seg.tag == "SE":
			if not tx or tx.se:
				_error(errors, "STRAY_SE", "SE without its ST.", seg.position)
				continue
			tx.se = seg
			if seg.get(2) != tx.control:
				_error(
					errors, "ST_CONTROL", f"SE02 {seg.get(2)} doesn't match ST02 {tx.control}.", seg.position
				)
			count = len(tx.segments) + 2
			if not _count_is(seg.get(1), count):
				_error(
					errors, "SE_COUNT", f"SE01 says {seg.get(1)} segments; the set has {count}.", seg.position
				)
		else:
			if not tx or tx.se:
				_error(errors, "STRAY_SEGMENT", f"{seg.tag} outside a transaction set.", seg.position)
				continue
			tx.segments.append(seg)
	if not iea:
		_error(errors, "MISSING_IEA", "The interchange has no IEA trailer.")
	else:
		if iea.get(2) != isa.get(13):
			_error(
				errors, "ISA_CONTROL", f"IEA02 {iea.get(2)} doesn't match ISA13 {isa.get(13)}.", iea.position
			)
		if not _count_is(iea.get(1), len(groups)):
			_error(
				errors, "IEA_COUNT", f"IEA01 says {iea.get(1)} groups; there are {len(groups)}.", iea.position
			)
	for g in groups:
		if not g.ge:
			_error(errors, "MISSING_GE", "A group has no GE trailer.", g.gs.position)
			continue
		if g.ge.get(2) != g.control:
			_error(errors, "GS_CONTROL", f"GE02 {g.ge.get(2)} doesn't match GS06 {g.control}.", g.ge.position)
		if not _count_is(g.ge.get(1), len(g.transactions)):
			_error(
				errors,
				"GE_COUNT",
				f"GE01 says {g.ge.get(1)} sets; the group has {len(g.transactions)}.",
				g.ge.position,
			)
		for t in g.transactions:
			if not t.se:
				_error(errors, "MISSING_SE", "A transaction set has no SE trailer.", t.st.position)
			expected = FUNCTIONAL_IDS.get(t.set_id)
			if expected and g.gs.get(1) != expected:
				_error(
					errors,
					"GROUP_MISMATCH",
					f"A {t.set_id} is in a {g.gs.get(1)} group; it belongs in {expected}.",
					t.st.position,
				)
	return Interchange(isa, iea, groups, element_sep, component_sep, terminator, errors)


# Writing ------------------------------------------------------------------------------------------------------------
ELEMENT_SEP, COMPONENT_SEP, TERMINATOR = "*", ">", "~"


def clean(value) -> str:
	"""An element value with no delimiter in it and no line breaks; X12 text is upper case by custom, not rule."""
	text = "" if value is None else str(value)
	for ch in (ELEMENT_SEP, COMPONENT_SEP, TERMINATOR, "\r", "\n", "^"):
		text = text.replace(ch, " ")
	return text.strip()


def segment(*elements) -> str:
	"""One segment, trailing empty elements dropped."""
	values = [clean(e) for e in elements]
	while len(values) > 1 and values[-1] == "":
		values.pop()
	return ELEMENT_SEP.join(values) + TERMINATOR


def envelope(
	*,
	sender: tuple[str, str],
	receiver: tuple[str, str],
	gs_sender: str,
	gs_receiver: str,
	usage: str,
	isa_control: int,
	gs_control: int,
	set_id: str,
	transactions: list[tuple[int, list[list]]],
	now: datetime,
) -> str:
	"""An interchange with one functional group: `transactions` is [(st_control, [segment elements, …])], the body
	segments only; ST/SE, GS/GE and ISA/IEA are added with their counts and control numbers."""
	isa = ELEMENT_SEP.join(
		[
			"ISA",
			"00",
			" " * 10,
			"00",
			" " * 10,
			clean(sender[0]).ljust(2)[:2],
			clean(sender[1]).ljust(15)[:15],
			clean(receiver[0]).ljust(2)[:2],
			clean(receiver[1]).ljust(15)[:15],
			now.strftime("%y%m%d"),
			now.strftime("%H%M"),
			"U",
			"00401",
			f"{isa_control:09d}",
			"0",
			"T" if usage == "Test" else "P",
			COMPONENT_SEP,
		]
	)
	out = [isa + TERMINATOR]
	out.append(
		segment(
			"GS",
			FUNCTIONAL_IDS[set_id],
			gs_sender,
			gs_receiver,
			now.strftime("%Y%m%d"),
			now.strftime("%H%M"),
			gs_control,
			"X",
			VERSION,
		)
	)
	for st_control, body in transactions:
		control = f"{st_control:04d}"
		out.append(segment("ST", set_id, control))
		out.extend(segment(*s) for s in body)
		out.append(segment("SE", len(body) + 2, control))
	out.append(segment("GE", len(transactions), gs_control))
	out.append(segment("IEA", 1, f"{isa_control:09d}"))
	return "\n".join(out) + "\n"
