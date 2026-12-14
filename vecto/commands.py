# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Bench commands: `bench --site <site> vecto-demo load|clear` (brief 0019)."""

import click
from frappe.commands import get_site, pass_context


@click.command("vecto-demo")
@click.argument("action", type=click.Choice(["load", "clear"]))
@pass_context
def vecto_demo(context, action):
	"""Load or clear Vecto's fictional US demo data."""
	import frappe

	from vecto.services import demo

	site = get_site(context)
	frappe.init(site=site)
	frappe.connect()
	try:
		frappe.set_user("Administrator")
		result = demo.load_demo() if action == "load" else demo.clear_demo()
		if result.get("ok"):
			frappe.db.commit()
		else:
			frappe.db.rollback()
		for error in result.get("errors") or []:
			click.secho(f"{error['code']}: {error['message']}", fg="red")
		for label, counts in (("Created", result.get("counts")), ("Deleted", result.get("deleted"))):
			for doctype, count in (counts or {}).items():
				click.echo(f"{label} {count} {doctype}")
		for row in result.get("kept") or []:
			click.secho(f"Kept {row['doctype']} {row['name']}: other data links to it", fg="yellow")
		if not result.get("ok"):
			raise SystemExit(1)
	finally:
		frappe.destroy()


commands = [vecto_demo]
