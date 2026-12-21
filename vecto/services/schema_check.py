# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""A small JSON Schema validator for the subset the Vecto UI schemas use (brief 0023): type, required, properties,
additionalProperties (false), items, enum, pattern, minimum, maximum, minItems, uniqueItems, anyOf. Vecto adds no dependency for this;
a schema using anything else is rejected, so the contract can't silently stop being checked."""

import re

TYPES = {
	"object": dict,
	"array": list,
	"string": str,
	"boolean": bool,
	"integer": int,
	"number": (int, float),
}
KNOWN = {
	"$schema",
	"$id",
	"title",
	"description",
	"type",
	"required",
	"properties",
	"additionalProperties",
	"items",
	"enum",
	"pattern",
	"minimum",
	"maximum",
	"minItems",
	"uniqueItems",
	"anyOf",
}


def errors(value, schema: dict, path: str = "") -> list[str]:
	"""Every way `value` breaks `schema`, as "path: message" strings; [] when it's valid."""
	unknown = set(schema) - KNOWN
	if unknown:
		return [f"{path or '/'}: schema uses unsupported keywords {sorted(unknown)}"]
	if "anyOf" in schema:
		found = [errors(value, option, path) for option in schema["anyOf"]]
		if all(found):
			# A schema the checker can't read stays an error, whichever option it was in.
			unsupported = [e for f in found for e in f if "unsupported keywords" in e]
			return unsupported or [
				f"{path or '/'}: matches none of the allowed forms ({'; '.join(found[0])})"
			]
	kind = schema.get("type")
	if kind:
		expected = TYPES[kind]
		# bool is an int in Python; a JSON true is never an integer or number here.
		if not isinstance(value, expected) or (kind in ("integer", "number") and isinstance(value, bool)):
			return [f"{path or '/'}: expected {kind}"]
	out = []
	if "enum" in schema and value not in schema["enum"]:
		out.append(f"{path or '/'}: must be one of {schema['enum']}")
	if "pattern" in schema and isinstance(value, str) and not re.search(schema["pattern"], value):
		out.append(f"{path or '/'}: {value!r} doesn't match {schema['pattern']}")
	if "minimum" in schema and isinstance(value, int | float) and value < schema["minimum"]:
		out.append(f"{path or '/'}: must be at least {schema['minimum']}")
	if "maximum" in schema and isinstance(value, int | float) and value > schema["maximum"]:
		out.append(f"{path or '/'}: must be at most {schema['maximum']}")
	if isinstance(value, dict):
		for key in schema.get("required", []):
			if key not in value:
				out.append(f"{path}/{key}: is required")
		props = schema.get("properties", {})
		for key, item in value.items():
			if key in props:
				out += errors(item, props[key], f"{path}/{key}")
			elif schema.get("additionalProperties") is False:
				out.append(f"{path}/{key}: is not allowed")
	if isinstance(value, list):
		if "minItems" in schema and len(value) < schema["minItems"]:
			out.append(f"{path or '/'}: needs at least {schema['minItems']} item(s)")
		if schema.get("uniqueItems") and len({repr(v) for v in value}) < len(value):
			out.append(f"{path or '/'}: has repeated items")
		if "items" in schema:
			for i, item in enumerate(value):
				out += errors(item, schema["items"], f"{path}/{i}")
	return out
