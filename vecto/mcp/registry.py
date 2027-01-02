# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""One definition, two doors (ADR-0002, ADR-0007).

A Vecto tool is a thin function in `vecto/api/<noun>.py` with two decorators:

	@frappe.whitelist(methods=["GET"])  # POST for writes
	@vecto_tool(read_only=True)
	def search(...): ...

`@frappe.whitelist` must be written out: Frappe's `/api/v2/mcp` `search_methods` finds methods by
reading source for that decorator. `@vecto_tool` registers the function for the in-app chat as
`vecto_<noun>_<verb>`, maps `VectoError` to `{code, message, hint}`, audits every call in a Vecto Tool Call
row. `check_whitelist` (run by the tests) verifies the whitelist line matches `read_only`: GET for
reads, POST for writes, and POST for a read that takes a secret (`secret_args=True`).
"""

import ast
import functools
import inspect
import json
import re
import time
import types
import typing
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import frappe
from frappe.utils import cstr, sbool

from vecto.exceptions import VectoError
from vecto.services import idempotency

MCP_PATH = "/api/v2/mcp"
SOURCES = ("chat", "job", "mcp", "api")
# Load Status Log / service `source` values for each tool source. Vecto's own screens ("app") keep "API", as before.
SERVICE_SOURCE = {"chat": "Assistant", "job": "Assistant", "mcp": "MCP", "api": "API", "app": "API"}
# The only write a scheduled AI job commits itself (brief 0053): adding an item to its own run.
JOB_FLAG_TOOL = "vecto_ai_jobs_flag"
# Vecto's SPA sends this header so the audit can tell its calls from other REST callers. A label, never a permission.
APP_HEADER = "X-Vecto-Source"
SECRET_KEY = re.compile(r"password|secret|token|api_key|web_key|authorization", re.IGNORECASE)
MAX_ARGS_BYTES = 10 * 1024
MAX_SUMMARY_CHARS = 500


@dataclass
class ToolSpec:
	name: str
	method: str
	fn: Callable
	read_only: bool
	destructive: bool
	idempotent: bool
	description: str
	input_schema: dict
	signature: inspect.Signature
	wrapper: Callable | None = field(default=None, repr=False)
	# Keys whose values are customer data the audit must not keep (EDI's raw X12), in the args and the result.
	private: tuple[str, ...] = ()
	# Private keys withheld without their size, for a value whose size alone would say what it is (a provider among
	# two: brief 0050). Every opaque key is private too.
	opaque: tuple[str, ...] = ()
	# (DocType, argument) naming the one record a call is about, for the audit when its result has no preview.
	record: tuple[str, str] | None = None
	# A read that takes a secret (a key to test): whitelisted for POST, so the secret stays out of URLs and the web
	# server's access logs (brief 0050).
	secret_args: bool = False

	def as_dict(self) -> dict:
		return {
			"name": self.name,
			"method": self.method,
			"description": self.description,
			"input_schema": self.input_schema,
			"annotations": {
				"readOnlyHint": self.read_only,
				"destructiveHint": self.destructive,
				"idempotentHint": self.idempotent,
			},
		}


_REGISTRY: dict[str, ToolSpec] = {}


def vecto_tool(
	*,
	read_only: bool,
	destructive: bool = False,
	idempotent: bool = False,
	name: str | None = None,
	private: tuple[str, ...] = (),
	record: tuple[str, str] | None = None,
	secret_args: bool = False,
	opaque: tuple[str, ...] = (),
):
	"""Register a function in `vecto/api/<noun>.py` as a Vecto tool. See the module docstring."""

	def decorator(fn: Callable) -> Callable:
		doc = inspect.getdoc(fn) or ""
		prefix = "READ:" if read_only else "WRITE:"
		if not doc.startswith(prefix):
			raise TypeError(f"{fn.__module__}.{fn.__name__}: docstring must start with {prefix!r}")
		if not read_only:
			_check_write_signature(fn)

		spec = ToolSpec(
			name=name or chat_name(fn.__module__, fn.__name__),
			method=f"{fn.__module__}.{fn.__name__}",
			fn=fn,
			read_only=read_only,
			destructive=destructive,
			idempotent=idempotent,
			description=_summary(doc),
			input_schema=input_schema(fn, doc),
			signature=inspect.signature(fn),
			private=tuple(dict.fromkeys((*private, *opaque))),
			opaque=tuple(opaque),
			record=tuple(record) if record else _module_record(fn),
			secret_args=secret_args,
		)

		@functools.wraps(fn)
		def wrapper(*args, **kwargs):
			return _run(spec, args, kwargs)

		spec.wrapper = wrapper
		_REGISTRY[spec.name] = spec
		return wrapper

	return decorator


def _module_record(fn: Callable) -> tuple[str, str] | None:
	"""A tool module whose `name` argument always means one DocType says so with `RECORD_DOCTYPE`; a tool in it that
	takes `name` is about that record, for the audit. A tool whose `name` means another DocType declares `record=`."""
	doctype = fn.__globals__.get("RECORD_DOCTYPE")
	return (doctype, "name") if doctype and "name" in inspect.signature(fn).parameters else None


def chat_name(module: str, fn_name: str) -> str:
	"""vecto.api.load + transition -> vecto_load_transition."""
	noun = module.rsplit(".", 1)[-1]
	return f"vecto_{noun}_{fn_name}"


# --- registry API for the in-app chat ---------------------------------------------------------------


def get_tools() -> list[dict]:
	"""Every registered tool: {name, method, description, input_schema, annotations}."""
	_load_api_modules()
	return [spec.as_dict() for spec in sorted(_REGISTRY.values(), key=lambda s: s.name)]


def get_spec(name: str) -> ToolSpec | None:
	"""The registered tool with this chat name, if any."""
	_load_api_modules()
	return _REGISTRY.get(name)


def tool_counts() -> dict:
	"""How many Vecto tools read and how many write: the assistant panel shows them."""
	_load_api_modules()
	reads = sum(1 for spec in _REGISTRY.values() if spec.read_only)
	return {"reads": reads, "writes": len(_REGISTRY) - reads}


def check_whitelist(spec: ToolSpec) -> None:
	"""The source must read `@frappe.whitelist(methods=[GET or POST])` directly above `@vecto_tool`.

	Checked in the source, as Frappe's discovery reads it, not by function identity: test runners
	re-import modules, which makes identity checks against `frappe.whitelisted` unreliable.
	"""
	expected = ["GET"] if spec.read_only and not spec.secret_args else ["POST"]
	node = _function_node(inspect.getsourcefile(spec.fn), spec.fn.__name__)
	names = [_decorator_name(d) for d in node.decorator_list] if node else []
	if "frappe.whitelist" not in names or names.index("frappe.whitelist") + 1 >= len(names):
		raise TypeError(f"{spec.method}: put @frappe.whitelist(methods={expected}) above @vecto_tool")
	position = names.index("frappe.whitelist")
	call = node.decorator_list[position]
	methods = next((k.value for k in getattr(call, "keywords", []) if k.arg == "methods"), None)
	if names[position + 1] != "vecto_tool" or not methods or ast.literal_eval(methods) != expected:
		raise TypeError(f"{spec.method}: put @frappe.whitelist(methods={expected}) above @vecto_tool")


def _function_node(path: str, name: str) -> ast.FunctionDef | None:
	tree = ast.parse(open(path).read(), filename=path)
	return next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name), None)


def _decorator_name(decorator: ast.expr) -> str:
	target = decorator.func if isinstance(decorator, ast.Call) else decorator
	return ast.unparse(target)


def call_tool(name: str, args: dict | None = None, *, source: str = "chat") -> Any:
	"""Run a tool in-process as the current user, audited with source `chat` (or `job`, for a scheduled AI job)."""
	_load_api_modules()
	spec = _REGISTRY.get(name)
	if not spec:
		raise VectoError("UNKNOWN_TOOL", f"No Vecto tool named {name}")
	previous = frappe.flags.get("vecto_tool_source")
	frappe.flags.vecto_tool_source = source if source in ("chat", "job") else "chat"
	try:
		return frappe.get_attr(spec.method)(**frappe.get_newargs(spec.fn, args or {}))
	finally:
		frappe.flags.vecto_tool_source = previous


def current_source() -> str:
	"""`chat` inside call_tool, `mcp` for requests to /api/v2/mcp, `app` from Vecto's own screens, else `api`."""
	if frappe.flags.get("vecto_tool_source") in SOURCES:
		return frappe.flags.vecto_tool_source
	request = getattr(frappe.local, "request", None)
	path = (getattr(request, "path", "") or "").rstrip("/")
	if path == MCP_PATH:
		return "mcp"
	if request is not None and cstr(frappe.get_request_header(APP_HEADER)).strip().lower() == "app":
		return "app"
	return "api"


def service_source() -> str:
	"""The source value services record (e.g. Load Status Log): Assistant, MCP or API."""
	return SERVICE_SOURCE[current_source()]


def _load_api_modules():
	"""Import vecto/api modules so their decorators have registered."""
	import importlib
	import pkgutil

	import vecto.api as api_pkg

	for module in pkgutil.iter_modules(api_pkg.__path__):
		if not module.ispkg:
			importlib.import_module(f"vecto.api.{module.name}")


# --- call, error mapping, audit ----------------------------------------------------------------------


def _run(spec: ToolSpec, args: tuple, kwargs: dict) -> Any:
	started = time.monotonic()
	called_at = str(frappe.utils.now_datetime())
	source = current_source()
	bound = _bound_args(spec, args, kwargs)
	status, error_code, summary = "Success", None, None
	try:
		result = _call(spec, args, kwargs, bound)
		if isinstance(result, dict) and result.get("ok") is False and result.get("errors"):
			status, error_code = "Error", result["errors"][0].get("code")
		summary = result
		return result
	except VectoError as e:
		status, error_code = "Error", e.code
		if spec.read_only:
			summary = e.message
			if frappe.flags.get("vecto_tool_source") in ("chat", "job"):
				raise  # Vecto AI's loop reads the code (brief 0049); REST and MCP get a plain validation error
			raise frappe.ValidationError(_error_text(e)) from None
		summary = {"ok": False, "errors": [e.as_dict()]}
		return summary
	except Exception as e:
		status, error_code, summary = "Error", type(e).__name__, str(e)
		raise
	finally:
		_audit(
			{
				"tool": spec.name,
				"method": spec.method,
				"called_at": called_at,
				"source": source,
				"user": frappe.session.user,
				"status": status,
				"error_code": error_code,
				"dry_run": 1 if "dry_run" in bound and sbool(bound["dry_run"]) else 0,
				# A preview sent with the key as a header keeps it too, so its confirm can be linked to it (brief 0048).
				"idempotency_key": _audit_key(spec, bound),
				"replayed": 1 if isinstance(summary, dict) and summary.get("replayed") else 0,
				"duration_ms": int((time.monotonic() - started) * 1000),
				"args": redact(bound, private=spec.private, opaque=spec.opaque),
				"result_summary": _summarise(_masked_result(summary, spec.private, spec.opaque)),
				**_captured(spec, bound, summary),
				# Calls a Vecto AI answer made (brief 0049): its chat and answer, for the entry's Conversation Context.
				**{
					k: v
					for k, v in (frappe.flags.get("vecto_chat") or {}).items()
					if k in ("conversation", "chat_message", "key_kind", "job_run")
				},
			}
		)


def _captured(spec: ToolSpec, bound: dict, result) -> dict:
	"""What the AI Audit Log shows beyond the call itself (brief 0048): the record it is about, how many records a
	list returned, the error's message and What Changed. Never raises: the audit must not break a call."""
	try:
		out: dict = {}
		changes = []
		if isinstance(result, dict):
			preview = result.get("preview")
			if isinstance(preview, dict) and isinstance(preview.get("changes"), list):
				changes = [c for c in preview["changes"] if isinstance(c, dict)]
			if isinstance(result.get("total"), int):
				out["result_count"] = str(result["total"])  # text, so "no count" stays empty
			elif isinstance(result.get("items"), list):
				out["result_count"] = str(len(result["items"]))
			errors = result.get("errors")
			if (
				result.get("ok") is False
				and isinstance(errors, list)
				and errors
				and isinstance(errors[0], dict)
			):
				out["error_message"] = cstr(errors[0].get("message"))[:500] or None
		elif isinstance(result, str):
			out["error_message"] = result[:500] or None
		# A create is about the record it made, even when the preview also names others (a tender's load).
		created = _created(changes, result)
		first = next((c for c in changes if c.get("doctype") and _named(c)), None)
		if created:
			out["record_doctype"], out["record_name"] = created
		elif first:
			out["record_doctype"], out["record_name"] = first["doctype"], cstr(first["name"])
		elif not _is_list(result):  # a list's `load` is a filter, not the record it is about
			doctype, arg = spec.record or next(
				((dt, a) for a, dt in _record_args().items() if a in bound), (None, None)
			)
			if doctype and isinstance(bound.get(arg), str) and bound[arg].strip():
				out["record_doctype"], out["record_name"] = doctype, bound[arg].strip()
		if changes:
			out["changes"] = _changes_text(changes, spec.private, spec.opaque)
		# Looked up now, in the call's own transaction: the audit job may run before a new record is committed.
		from vecto.services.tool_audit import with_record

		out = with_record({**out, "user": frappe.session.user})
		out.pop("user")
		return out
	except Exception:
		frappe.logger("vecto").error(f"Vecto Tool Call details not read: {spec.name}", exc_info=True)
		return {}


def _named(change: dict) -> bool:
	"""A change about an existing record: a new one's preview has no name, or the placeholder "new"
	(exceptions, check calls)."""
	return bool(change.get("name")) and change.get("name") != "new"


def _created(changes: list, result) -> tuple[str, str] | None:
	"""A confirmed create: its preview names the DocType but not the record (it had none yet); the result carries the
	new record's ID under the tool's own key (`load`, `tender`…), so take the value that is a record of that type."""
	if not (isinstance(result, dict) and result.get("ok") and not result.get("dry_run")):
		return None
	doctype = next((c["doctype"] for c in changes if c.get("doctype") and not _named(c)), None)
	if not doctype:
		return None
	for value in result.values():
		value = value.get("name") if isinstance(value, dict) else value  # `claim: {name, …}`
		if isinstance(value, str) and 0 < len(value) <= 140 and frappe.db.exists(doctype, value):
			return doctype, value
	return None


def _is_list(result) -> bool:
	return isinstance(result, dict) and (isinstance(result.get("items"), list) or "total" in result)


def _record_args() -> dict:
	from vecto.services.tool_audit import RECORD_ARGS

	return RECORD_ARGS


def _masked_result(result, private: tuple[str, ...], opaque: tuple[str, ...] = ()):
	"""The result as the audit keeps it: private keys withheld, and its preview's changes masked like What Changed
	(a change names its field in a value, so key-based withholding alone misses a secret's new value)."""
	result = _withhold(result, private, opaque) if private else result
	preview = result.get("preview") if isinstance(result, dict) else None
	if isinstance(preview, dict) and isinstance(preview.get("changes"), list):
		changes = [c for c in preview["changes"] if isinstance(c, dict)]
		result = {**result, "preview": {**preview, "changes": _masked_changes(changes, private, opaque)}}
	return result


def _changes_text(changes: list, private: tuple[str, ...], opaque: tuple[str, ...] = ()) -> str:
	"""The preview's changes as JSON: a secret field's values masked, private fields withheld, at most 10 KB. Past
	that, whole changes are kept in order while they fit, then `{"omitted": n}` says how many were left out."""
	masked = _masked_changes(changes, private, opaque)
	text = json.dumps(masked, default=str)
	if len(text.encode()) <= MAX_ARGS_BYTES:
		return text
	kept, size = [], 64  # room for the brackets and the omitted marker
	for c in masked:
		part = len(json.dumps(c, default=str).encode()) + 2
		if size + part > MAX_ARGS_BYTES:
			break
		kept.append(c)
		size += part
	return json.dumps([*kept, {"omitted": len(masked) - len(kept)}], default=str)


def _masked_changes(changes: list, private: tuple[str, ...], opaque: tuple[str, ...] = ()) -> list:
	masked = []
	for c in _withhold(changes, private, opaque) if private else changes:
		c = dict(c)
		if c.get("field") in private:  # a private field's values, as in the args: kept as their size
			for side in ("from", "to"):
				if c.get(side) not in (None, ""):
					c[side] = _withheld(c[side], c.get("field") in opaque)
		elif _secret_field(c.get("doctype"), c.get("field")):
			for side in ("from", "to"):
				if c.get(side) not in (None, ""):
					c[side] = "***"
		masked.append(c)
	return masked


def _secret_field(doctype, field) -> bool:
	"""A field whose values the audit masks: its name looks secret, or it is a Password field."""
	if not field:
		return False
	if SECRET_KEY.search(str(field)):
		return True
	try:
		df = frappe.get_meta(doctype).get_field(field) if doctype else None
	except Exception:
		return False
	return bool(df and df.fieldtype == "Password")


def _error_text(e: VectoError) -> str:
	text = f"{e.code}: {e.message}"
	return f"{text} ({e.hint})" if e.hint else text


def _bound_args(spec: ToolSpec, args: tuple, kwargs: dict) -> dict:
	"""Arguments by name, with the function's defaults filled in."""
	try:
		bound = spec.signature.bind_partial(*args, **kwargs)
	except TypeError:
		return dict(kwargs)
	bound.apply_defaults()
	return dict(bound.arguments)


# --- write contract (ADR-0003, brief 0006) ----------------------------------------------------------


def _check_write_signature(fn: Callable) -> None:
	"""Write tools must take `dry_run` defaulting to True and an optional `idempotency_key`."""
	params = inspect.signature(fn).parameters
	dry_run, key = params.get("dry_run"), params.get("idempotency_key")
	if dry_run is None or dry_run.default is not True or key is None or key.default is not None:
		raise TypeError(
			f"{fn.__module__}.{fn.__name__}: write tools need `dry_run: bool | str = True` and "
			"`idempotency_key: str | None = None`"
		)


def _call(spec: ToolSpec, args: tuple, kwargs: dict, bound: dict) -> Any:
	"""Reads and dry runs call through; commits need a key and run once per (user, tool, key)."""
	if spec.read_only or sbool(bound.get("dry_run", True)):
		return spec.fn(*args, **kwargs)
	if frappe.flags.get("vecto_job_run") and spec.name != JOB_FLAG_TOOL:
		# A scheduled AI job never commits a change (brief 0053, decision 5): whatever asks, inside its run every write
		# stays a preview until a person confirms it.
		return {
			"ok": False,
			"dry_run": False,
			"errors": [
				{
					"code": "NOT_IN_JOB",
					"message": "A scheduled AI job only drafts changes; a person confirms them.",
					"hint": None,
				}
			],
		}
	key = (bound.get("idempotency_key") or _header_key() or "").strip()
	if not key:
		return {
			"ok": False,
			"dry_run": False,
			"errors": [
				{
					"code": "IDEMPOTENCY_KEY_REQUIRED",
					"message": "idempotency_key is required when dry_run is false",
					"hint": "Send a unique string (argument or Idempotency-Key header), and reuse it to retry.",
				}
			],
		}
	bound["idempotency_key"] = key
	payload = {k: v for k, v in bound.items() if k not in ("dry_run", "idempotency_key")}
	call_args = dict(bound)
	# A tool's private fields stay out of the replay record too, as out of the audit (TMS Admins read both).
	stored = (lambda result: _masked_result(result, spec.private, spec.opaque)) if spec.private else None
	return idempotency.run_once(spec.method, key, payload, lambda: spec.fn(**call_args), stored=stored)


def _audit_key(spec: ToolSpec, bound: dict) -> str | None:
	"""The key the audit shows: the argument, else the Idempotency-Key header. For previews too: only commits replay."""
	if spec.read_only:
		return None
	return cstr(bound.get("idempotency_key") or _header_key() or "").strip()[:140] or None


def _header_key() -> str | None:
	if not getattr(frappe.local, "request", None):
		return None
	return frappe.get_request_header("Idempotency-Key")


def _withheld(value, opaque: bool = False) -> str:
	return "<withheld>" if opaque else f"<withheld: {len(str(value))} chars>"


def _withhold(value, private: tuple[str, ...], opaque: tuple[str, ...] = ()):
	"""`value` with the private keys' values replaced by their size (opaque ones without it), at any depth."""
	if isinstance(value, dict):
		return {
			k: _withheld(v, k in opaque) if k in private and v else _withhold(v, private, opaque)
			for k, v in value.items()
		}
	if isinstance(value, list):
		return [_withhold(v, private, opaque) for v in value]
	return value


def redact(values: dict, private: tuple[str, ...] = (), opaque: tuple[str, ...] = ()) -> str:
	"""JSON of the args with secret-looking keys masked, and `private` keys withheld, truncated to 10 KB."""
	values = _withhold(values, private, opaque) if private else values

	def mask(value):
		if isinstance(value, str) and value.lstrip()[:1] in ("{", "["):
			# A dict or list sent as a JSON string (REST form data, some MCP clients): mask inside it too
			try:
				parsed = json.loads(value)
			except ValueError:
				return value
			return json.dumps(mask(parsed), default=str) if isinstance(parsed, dict | list) else value
		if isinstance(value, dict):
			return {k: "***" if SECRET_KEY.search(str(k)) else mask(v) for k, v in value.items()}
		if isinstance(value, list):
			return [mask(v) for v in value]
		return value

	text = json.dumps(mask(values), default=str)
	if len(text.encode()) > MAX_ARGS_BYTES:
		text = json.dumps({"truncated": text.encode()[: MAX_ARGS_BYTES - 64].decode(errors="ignore")})
	return text


def _summarise(value) -> str | None:
	if value is None:
		return None
	text = value if isinstance(value, str) else json.dumps(value, default=str)
	return text[:MAX_SUMMARY_CHARS]


def _audit(row: dict) -> None:
	"""Write the audit row outside the request transaction.

	Frappe's /api/v2/mcp rolls back everything a GET-only method writes, and failed calls roll back too,
	so the row goes through the `short` queue instead of the current transaction (brief 0005).
	"""
	try:
		frappe.enqueue("vecto.mcp.registry.write_audit", queue="short", row=row)
	except Exception:
		frappe.logger("vecto").error(f"Vecto Tool Call audit not queued: {row.get('tool')}", exc_info=True)


def write_audit(row: dict) -> str:
	"""Background job: insert one Vecto Tool Call row."""
	# ignore_permissions: Vecto Tool Call is insert-only and no role may create it by hand (ADR-0007 §6).
	from vecto.services.tool_audit import with_record

	# The registry looks the record up during the call; rows from elsewhere are looked up here.
	row = row if row.get("record_title") else with_record(row)
	doc = frappe.get_doc({"doctype": "Vecto Tool Call", **row}).insert(ignore_permissions=True)
	return doc.name


# --- JSON Schema from type hints and the docstring ---------------------------------------------------


def input_schema(fn: Callable, doc: str) -> dict:
	hints = typing.get_type_hints(fn)
	descriptions = _arg_descriptions(doc)
	properties, required = {}, []
	for param in inspect.signature(fn).parameters.values():
		if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
			continue
		prop = _type_schema(hints.get(param.name, Any))
		if param.name in descriptions:
			prop["description"] = descriptions[param.name]
		if param.default is inspect.Parameter.empty:
			required.append(param.name)
		elif param.default is not None:
			prop["default"] = param.default
		properties[param.name] = prop
	schema = {"type": "object", "properties": properties}
	if required:
		schema["required"] = required
	return schema


def _type_schema(hint) -> dict:
	origin = typing.get_origin(hint)
	if origin in (typing.Union, types.UnionType):
		options = [a for a in typing.get_args(hint) if a is not type(None)]
		if bool in options:
			return {"type": "boolean"}  # bool | str: form posts send "0"/"1"
		if len(options) == 1:
			return _type_schema(options[0])
		return {"anyOf": [_type_schema(a) for a in options]}
	if origin is typing.Literal:
		return {"type": "string", "enum": list(typing.get_args(hint))}
	if origin in (list, tuple, set):
		item = typing.get_args(hint)
		return {"type": "array", "items": _type_schema(item[0]) if item else {}}
	if origin is dict or hint is dict:
		return {"type": "object"}
	return {
		str: {"type": "string"},
		int: {"type": "integer"},
		float: {"type": "number"},
		bool: {"type": "boolean"},
	}.get(hint, {})


def _summary(doc: str) -> str:
	return re.split(r"\n\s*(Args|Returns):", doc, maxsplit=1)[0].strip()


def _arg_descriptions(doc: str) -> dict:
	match = re.search(r"\n\s*Args:\s*\n(.*?)(\n\s*\n\s*\w+:\s*\n|\Z)", doc, re.DOTALL)
	if not match:
		return {}
	out, current, base = {}, None, None
	for line in match.group(1).splitlines():
		if not line.strip():
			continue
		indent = len(line) - len(line.lstrip())
		base = indent if base is None else base
		head = re.match(r"\s*(\w+)(?:\s*\([^)]*\))?:\s*(.*)", line)
		if head and indent == base:
			current = head.group(1)
			out[current] = head.group(2).strip()
		elif current and line.strip():
			out[current] += " " + line.strip()
	return out
