// Claims (brief 0044 part 2, boards 83–85): the list and the claim page. Pure logic only; the server works out every
// amount, deadline, progress step and what the user may do (services/claims.py).
import type { Column } from "@/list/columns"
import { formatAmount, formatDate, formatDay } from "@/list/format"
import { isComplete, type Condition, type FilterField } from "@/list/filters"
import { statusTone, type Tone } from "@/list/tones"
import { __ } from "@/translate"

// The fixed meaning of a configurable Claim Status (ADR-0006).
export type ClaimCategory = "Collecting Evidence" | "Under Review" | "Filed" | "Settled" | "Denied"
export const OPEN_CATEGORIES: ClaimCategory[] = ["Collecting Evidence", "Under Review"]

export type ClaimRow = {
	name: string
	claim_number: string
	status: string
	status_category: ClaimCategory | null
	status_color: string | null
	claim_type: string
	load: string
	load_number: string | null
	carrier: string | null
	carrier_title: string | null
	shipper: string | null
	shipper_title: string | null
	currency: string | null
	net_claim: number
	paid_amount: number
	filed_on: string | null
	next_deadline: string | null
	url: string | null
}

export type ClaimLine = {
	name?: string
	idx?: number
	kind: "Product" | "Salvage" | "Freight" | "Other"
	description: string | null
	amount: number | null
	source: string | null
	claimed: 0 | 1 | boolean
}
export type ClaimPayment = {
	name: string
	idx: number
	paid_on: string
	amount: number
	payer: string
	reference: string | null
}
export type ClaimFile = {
	name: string
	file_name: string
	file_url: string
	is_image: boolean
	created: string
	file_size: number
}
export type ProgressStep = { step: string; label: string; on: string | null; done: boolean }
export type ServerAction = "save" | "file" | "record_payment" | "settle" | "deny" | "reopen"
export type ClaimAction = Exclude<ServerAction, "save">

export type ClaimDetail = {
	name: string
	claim_number: string
	status: string
	status_category: ClaimCategory | null
	status_color: string | null
	claim_type: string
	what_happened: string | null
	reported_by: string | null
	reported_on: string | null
	responsible_party: string | null
	responsible_carrier: string | null
	responsible_carrier_title: string | null
	why: string | null
	insurer: string | null
	policy_number: string | null
	customer_remedy: string | null
	file_to: string | null
	notes: string | null
	load: string
	load_number: string | null
	carrier: string | null
	carrier_title: string | null
	shipper: string | null
	shipper_title: string | null
	currency: string | null
	lines: ClaimLine[]
	payments: ClaimPayment[]
	claimed_amount: number
	salvage_amount: number
	freight_amount: number
	net_claim: number
	paid_amount: number
	insurance_limit: number | null
	insurance_currency: string | null
	over_insurance: boolean
	filed_on: string | null
	acknowledged_on: string | null
	decided_on: string | null
	settled_on: string | null
	denied_reason: string | null
	deadlines: { file_by: string | null; acknowledge_by: string | null; decide_by: string | null }
	next_deadline: string | null
	rules: { file_months: number; acknowledge_days: number; decide_days: number } // Settings → Claims
	progress: ProgressStep[]
	attachments: ClaimFile[]
	modified: string
	can_edit: boolean
	actions: ServerAction[]
	url: string | null
}

export const CLAIM_TYPES = ["Damage", "Shortage", "Loss"] as const
export const PARTIES = ["Carrier", "Shipper", "Consignee", "Broker", "Other"] as const
export const LINE_KINDS = ["Product", "Salvage", "Freight", "Other"] as const
export const PAYERS = ["Carrier", "Insurer", "Other"] as const

// --- list (board 83) ----------------------------------------------------------------------------------------------
export const CLAIM_LIST_PAGE = "claims"
const ID = "vecto.claims.list."
export const CLAIM_PINNED = [`${ID}claim`]
export const CLAIM_HIDDEN = [`${ID}paid`]

/** The status's own colour, from Claim Status (configurable, ADR-0006). */
export function claimTone(row: Pick<ClaimRow, "status_color">): Tone {
	return statusTone(row.status_color)
}

export function claimColumns(): Column<ClaimRow>[] {
	return [
		{
			key: `${ID}claim`,
			label: __("Claim"),
			width: 96,
			kind: "id",
			sortField: "claim_number",
			value: (r) => r.claim_number,
		},
		{
			key: `${ID}status`,
			label: __("Status"),
			width: 150,
			kind: "badge",
			sortField: "status",
			value: (r) => r.status,
			tone: claimTone,
		},
		{
			key: `${ID}type`,
			label: __("Type"),
			width: 90,
			kind: "text",
			sortField: "claim_type",
			value: (r) => __(r.claim_type),
		},
		{ key: `${ID}load`, label: __("Load"), width: 90, kind: "id", value: (r) => r.load_number || "—" },
		{ key: `${ID}carrier`, label: __("Carrier"), width: 170, kind: "text", value: (r) => r.carrier_title },
		{ key: `${ID}customer`, label: __("Customer"), width: 150, kind: "text", value: (r) => r.shipper_title },
		{
			key: `${ID}amount`,
			label: __("Claim Amount"),
			width: 120,
			align: "right",
			kind: "money",
			sortField: "net_claim",
			value: (r) => formatAmount(r.net_claim, r.currency), // to the cent: the CSV export uses it too
		},
		{
			key: `${ID}paid`,
			label: __("Paid So Far"),
			width: 110,
			align: "right",
			kind: "money",
			value: (r) => (r.paid_amount ? formatAmount(r.paid_amount, r.currency) : "—"),
		},
		{
			key: `${ID}filed`,
			label: __("Filed"),
			width: 90,
			kind: "text",
			sortField: "filed_on",
			value: (r) => formatDay(r.filed_on),
		},
		{
			key: `${ID}next_deadline`,
			label: __("Next Deadline"),
			width: 120,
			kind: "text",
			sortField: "next_deadline",
			value: (r) => formatDate(r.next_deadline), // deadlines run past the year: shown with it
		},
	]
}

export type ClaimView = "open" | "all"
export function viewLabel(view: ClaimView): string {
	return view === "all" ? __("All Claims") : __("Open Claims")
}

export function claimFilterFields(): FilterField[] {
	return [
		{
			key: "status",
			label: __("Status"),
			ops: ["Is"],
			input: { kind: "link", doctype: "Claim Status", titleField: "status_name" },
		},
		{
			key: "carrier",
			label: __("Carrier"),
			ops: ["Is"],
			input: { kind: "link", doctype: "Carrier", titleField: "carrier_name" },
		},
		{
			key: "shipper",
			label: __("Customer"),
			ops: ["Is"],
			input: { kind: "link", doctype: "Shipper", titleField: "shipper_name" },
		},
	]
}

/** Search arguments for `vecto.api.claim.search`; incomplete conditions are ignored. The view stays the one shown:
 * a settled status is found from All Claims, as the toolbar says. */
export function claimSearchArgs(view: ClaimView, conditions: Condition[]): Record<string, unknown> {
	const args: Record<string, unknown> = { view }
	for (const c of conditions.filter(isComplete)) {
		if (c.field === "status" || c.field === "carrier" || c.field === "shipper") args[c.field] = c.value
	}
	return args
}

export const CLAIM_SORTS: { field: string; label: string }[] = [
	{ field: "claim_number", label: __("Claim") },
	{ field: "status", label: __("Status") },
	{ field: "claim_type", label: __("Type") },
	{ field: "net_claim", label: __("Claim Amount") },
	{ field: "filed_on", label: __("Filed") },
	{ field: "next_deadline", label: __("Next Deadline") },
]
// With no sort chosen, the server lists the next deadline first, then the newest (board 83).

export type ClaimGroup = { key: string; label: string; field: string; value: (r: ClaimRow) => string }
export const CLAIM_GROUPS: ClaimGroup[] = [
	{ key: "status", label: __("Status"), field: "status", value: (r) => r.status },
	{ key: "type", label: __("Type"), field: "claim_type", value: (r) => __(r.claim_type) },
]

// --- the claim page (boards 84 and 85) ----------------------------------------------------------------------------
export type Tile = { key: string; label: string; value: string; note: string }

/** Board 84's four tiles. Salvage shows as a negative amount: it comes off the claim. */
export function tiles(c: ClaimDetail): Tile[] {
	const cur = c.currency
	const count = (kind: ClaimLine["kind"]) => c.lines.filter((l) => l.kind === kind && claimedLine(l)).length
	const products = count("Product") + count("Other")
	const salvage = count("Salvage")
	return [
		{
			key: "claimed",
			label: __("Claimed"),
			value: formatAmount(c.claimed_amount, cur),
			note: products === 1 ? __("1 line") : __("{0} lines", [String(products)]),
		},
		{
			key: "salvage",
			label: __("Salvage"),
			value: c.salvage_amount ? `−${formatAmount(c.salvage_amount, cur)}` : formatAmount(0, cur),
			note: salvage ? __("comes off the claim") : __("none"),
		},
		{
			key: "net",
			label: __("Proposed Net Claim"),
			value: formatAmount(c.net_claim, cur),
			note: c.filed_on ? __("filed {0}", [formatDay(c.filed_on)]) : __("not sent yet"),
		},
		{
			key: "paid",
			label: __("Paid So Far"),
			value: formatAmount(c.paid_amount, cur),
			note:
				!c.filed_on && !c.payments.length
					? __("not filed yet")
					: c.payments.length === 1
						? __("1 payment")
						: __("{0} payments", [String(c.payments.length)]),
		},
	]
}

export const claimedLine = (l: Pick<ClaimLine, "claimed">) => !!Number(l.claimed)

/** A line in the save preview: everything a save stores, so a change to any of it shows. */
export function lineText(l: ClaimLine, currency: string | null): string {
	const claimed = claimedLine(l) ? __("claimed") : __("not claimed")
	return `${__(l.kind)} · ${l.description || "—"} · ${formatAmount(Number(l.amount) || 0, currency)} · ${l.source || "—"} · ${claimed}`
}

/** A line's amount as the Amounts table shows it: salvage negative, a line not claimed in its own words. */
export function lineAmount(l: ClaimLine, currency: string | null): string {
	// The amount as recorded; a line not claimed says so in its source and the net claim leaves it out.
	const amount = Number(l.amount) || 0
	if (l.kind === "Salvage" && claimedLine(l)) return `−${formatAmount(amount, currency)}`
	return formatAmount(amount, currency)
}
export function lineSource(l: ClaimLine): string {
	if (!claimedLine(l)) return l.source ? __("{0} · not claimed", [l.source]) : __("Not claimed")
	return l.source || "—"
}

/** Who Pays, in words: "Pecos Valley Carriers", or the party when it isn't a carrier. */
export function responsibleText(c: ClaimDetail): string {
	if (c.responsible_party === "Carrier")
		return c.responsible_carrier_title || c.carrier_title || __("Carrier")
	return c.responsible_party ? __(c.responsible_party) : "—"
}

/** Board 84's deadline rows: the dates once known, the rule until then. */
export function deadlineRows(c: ClaimDetail) {
	const ruled = (date: string | null, n: number | undefined) =>
		date ? formatDate(date) : n ? __("{0} days after filing", [String(n)]) : __("After filing")
	const days = { ack: c.rules?.acknowledge_days, decide: c.rules?.decide_days }
	// A settled or denied claim has no deadline left (as next_deadline on the server): every row reads as done.
	const closed = c.status_category === "Settled" || c.status_category === "Denied"
	return [
		{
			key: "file",
			label: __("File With Carrier By"),
			value: c.deadlines.file_by
				? formatDate(c.deadlines.file_by)
				: c.rules?.file_months
					? __("{0} months after delivery", [String(c.rules.file_months)])
					: __("After delivery"),
			done: closed || !!c.filed_on,
		},
		{
			key: "acknowledge",
			label: __("Carrier Must Acknowledge"),
			value: ruled(c.deadlines.acknowledge_by, days.ack),
			done: closed || !!c.acknowledged_on,
		},
		{
			key: "decide",
			label: __("Carrier Must Decide"),
			value: ruled(c.deadlines.decide_by, days.decide),
			done: closed || !!c.decided_on,
		},
	]
}

/** A step's line under its label (board 84: "11 Dec", "Not yet"). */
export function stepNote(s: ProgressStep): string {
	return s.on ? formatDate(s.on.slice(0, 10)) : s.step === "filed" ? __("Not yet") : "—"
}

export const formatFileSize = (bytes: number) =>
	bytes >= 1048576
		? `${(bytes / 1048576).toFixed(1)} MB`
		: bytes >= 1024
			? `${Math.round(bytes / 1024)} KB`
			: `${bytes} B`

// --- actions ------------------------------------------------------------------------------------------------------
export type ActionSpec = {
	method: string
	title: string
	subtitle?: string
	confirm: string
	reason?: boolean // Deny needs one
}
export const CLAIM_ACTIONS: Record<ClaimAction, (c: ClaimDetail) => ActionSpec> = {
	file: (c) => ({
		method: "vecto.api.claim.file",
		title: __("File {0} With Carrier", [c.claim_number]),
		subtitle: __(
			"The claim is marked filed once the email is queued to go out; the preview shows its new status. If it can't be queued, nothing changes and you can retry.",
		),
		confirm: __("Confirm and Send"),
	}),
	record_payment: (c) => ({
		method: "vecto.api.claim.record_payment",
		title: __("Record Payment on {0}", [c.claim_number]),
		subtitle: __("Money received from the carrier or insurer. Nothing is posted to ERPNext."),
		confirm: __("Record Payment"),
	}),
	settle: (c) => ({
		method: "vecto.api.claim.settle",
		title: __("Settle {0}", [c.claim_number]),
		subtitle: __("Closes the claim: the carrier paid or agreed."),
		confirm: __("Settle"),
	}),
	deny: (c) => ({
		method: "vecto.api.claim.deny",
		title: __("Deny {0}", [c.claim_number]),
		subtitle: __("The carrier refused the claim. You can reopen it later to correct it and file again."),
		confirm: __("Deny"),
		reason: true,
	}),
	reopen: (c) => ({
		method: "vecto.api.claim.reopen",
		title: __("Reopen {0}", [c.claim_number]),
		subtitle: __(
			"Back to review, to correct it and file again: the filing and the carrier's dates are cleared; payments stay. The preview shows its new status.",
		),
		confirm: __("Reopen"),
	}),
}

export const ACTION_LABELS: Record<ClaimAction, string> = {
	file: __("File Claim With Carrier"),
	record_payment: __("Record Payment"),
	settle: __("Settle"),
	deny: __("Deny"),
	reopen: __("Reopen"),
}

/** The page's buttons for the server's actions, the primary one last (File in the Who Pays card on board 84). */
export function actionButtons(actions: ServerAction[] = []): ClaimAction[] {
	const has = new Set(actions)
	return (["deny", "reopen", "record_payment", "settle", "file"] as ClaimAction[]).filter((a) => has.has(a))
}

/** The fields a save may change now, by the server's rules: details and lines before filing, then the carrier's
 * dates and notes. */
export const DETAIL_FIELDS = [
	"status", // within Collecting Evidence and Under Review; File moves it on
	"claim_type",
	"what_happened",
	"reported_by",
	"responsible_party",
	"responsible_carrier",
	"why",
	"insurer",
	"policy_number",
	"customer_remedy",
	"file_to",
	"notes",
] as const
export const CARRIER_FIELDS = ["acknowledged_on", "decided_on", "notes"] as const
export function editableFields(c: ClaimDetail): Set<string> {
	if (c.can_edit) return new Set([...DETAIL_FIELDS, "lines"])
	if (c.actions.includes("save")) return new Set(CARRIER_FIELDS)
	return new Set()
}

export type ActionInputs = {
	picked: Set<string>
	amount: string | number
	paidOn: string
	payer: string
	reference: string
	reason: string
}

/** What an action's tool gets: the claim as read (`modified`, so a change since is refused) and the action's values.
 * File sends only the ticked photos and documents. */
export function actionArgs(
	action: ClaimAction,
	claim: ClaimDetail,
	inputs: ActionInputs,
): Record<string, unknown> {
	const out: Record<string, unknown> = { name: claim.name, modified: claim.modified }
	if (action === "file")
		out.attachments = claim.attachments.filter((f) => inputs.picked.has(f.name)).map((f) => f.name)
	if (action === "record_payment") {
		out.amount = Number(inputs.amount)
		out.paid_on = inputs.paidOn || null
		out.payer = inputs.payer
		out.reference = inputs.reference.trim() || null
	}
	if (action === "deny") out.reason = inputs.reason.trim()
	return out
}

/** The payment a Record Payment preview adds, or null. */
export function previewPayment(
	claim: ClaimDetail,
	preview: Record<string, unknown> | null,
): ClaimPayment | null {
	const rows = (preview?.claim as ClaimDetail | undefined)?.payments ?? []
	return rows.length > claim.payments.length ? rows[rows.length - 1] : null
}

/** What Confirm sends on top of the previewed values, so the write is the one previewed: the filing email's token
 * (the server refuses another, PREVIEW_CHANGED), and the payment's date as the preview resolved it. */
export function confirmPins(
	action: ClaimAction,
	claim: ClaimDetail,
	preview: Record<string, unknown>,
): Record<string, unknown> {
	if (action === "file") return { confirm: preview.confirm }
	if (action === "record_payment") {
		const p = previewPayment(claim, preview)
		return p ? { paid_on: p.paid_on } : {}
	}
	return {}
}
