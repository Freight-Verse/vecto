# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Brief 0043: TMS Finance reads ERPNext Sales Invoices and Payment Entries, for Receivables Aging."""

from vecto.install import grant_finance_reads


def execute():
	grant_finance_reads()
