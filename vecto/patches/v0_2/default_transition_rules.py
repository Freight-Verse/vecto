# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Brief 0034: existing sites get the default transition rules: a reason for a move back to Planning from Tendering
or Covered by a person. Skipped when the site already has rules."""

from vecto.services.transition_rules import create_default_rules


def execute():
	create_default_rules()
