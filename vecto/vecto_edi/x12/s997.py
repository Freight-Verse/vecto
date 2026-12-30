# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""997 Functional Acknowledgment: one per functional group received, and reading the partner's."""

from __future__ import annotations

from vecto.vecto_edi.x12 import FUNCTIONAL_IDS, Group, Transaction


def build(group: Group, rejected: set[str]) -> list[list]:
	"""AK1, an AK2/AK5 per set (A, or R for the controls in `rejected`), AK9."""
	body: list[list] = [["AK1", group.gs.get(1), group.control]]
	for t in group.transactions:
		body.append(["AK2", t.set_id, t.control])
		body.append(["AK5", "R" if t.control in rejected else "A"])
	count = len(group.transactions)
	accepted = count - len([t for t in group.transactions if t.control in rejected])
	code = "A" if accepted == count else "R" if accepted == 0 else "P"
	body.append(["AK9", code, count, count, accepted])
	return body


def read(tx: Transaction) -> dict:
	"""{group_control, functional_id, sets: {st_control: "A"|"R"|"E"}, group: "A"|"R"|"P"|"E"}."""
	out: dict = {"group_control": "", "functional_id": "", "sets": {}, "set_ids": {}, "group": ""}
	current = None
	for seg in tx.segments:
		if seg.tag == "AK1":
			out["functional_id"], out["group_control"] = seg.get(1), seg.get(2)
		elif seg.tag == "AK2":
			current = seg.get(2)
			out["set_ids"][current] = seg.get(1)
		elif seg.tag == "AK5" and current is not None:
			out["sets"][current] = seg.get(1)
			current = None
		elif seg.tag == "AK9":
			out["group"] = seg.get(1)
	return out


def set_for(functional_id: str) -> str | None:
	return next((s for s, f in FUNCTIONAL_IDS.items() if f == functional_id), None)
