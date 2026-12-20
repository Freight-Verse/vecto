import type { Column } from "@/list/columns"
import { isComplete, type Condition, type FilterField } from "@/list/filters"
import { formatDay, formatNumber, formatPercent, formatStamp } from "@/list/format"
import type { Tone } from "@/list/tones"
import { __ } from "@/translate"
import type { CarrierRow, ComplianceState } from "@/types"

// The Carriers list (briefs 0022 and 0027, canvas board 15). Columns with stable, namespaced IDs (ADR-0010). Claims
// columns come with their epic.
export const CARRIER_LIST_PAGE = "carrier-list"
const ID = "vecto.carrier.list."
export const CARRIER_PINNED = [`${ID}name`]
export const CARRIER_HIDDEN = [`${ID}dot`, `${ID}on_time`]

// The server decides the state (the region's Compliance Policy, brief 0030); labels and tones only show it.
export const COMPLIANCE: Record<ComplianceState, { label: string; tone: Tone }> = {
	compliant: { label: __("Compliant"), tone: "success" },
	warning: { label: __("Warning"), tone: "warning" },
	review: { label: __("Review"), tone: "warning" },
	blocked: { label: __("Blocked"), tone: "danger" },
}
const STATES = Object.keys(COMPLIANCE) as ComplianceState[]
// The region's freshness window decides "out of date" on the server (24 hours by default).
const LAST_CHECK: Record<string, string> = {
	never: __("Never"),
	stale: __("Older Than Freshness"),
}
const INSURANCE: Record<string, string> = {
	expired: __("Expired"),
	within_30: __("Within 30 Days"),
	next_90: __("Next 90 Days"),
}

export function carrierColumns(): Column<CarrierRow>[] {
	return [
		{
			key: `${ID}name`,
			label: __("Carrier Name"),
			width: 190,
			kind: "id",
			sortField: "carrier_name",
			value: (r) => r.carrier_name,
		},
		{
			key: `${ID}mc`,
			label: __("MC Number"),
			width: 100,
			kind: "mono",
			sortField: "mc_number",
			value: (r) => r.mc_number,
		},
		{
			key: `${ID}dot`,
			label: __("USDOT"),
			width: 90,
			kind: "mono",
			sortField: "dot_number",
			value: (r) => r.dot_number,
		},
		{
			key: `${ID}compliance`,
			label: __("Compliance"),
			width: 116,
			kind: "badge",
			sortField: "compliance",
			value: (r) => COMPLIANCE[r.compliance]?.label,
			tone: (r) => COMPLIANCE[r.compliance]?.tone ?? "neutral",
			title: (r) => r.compliance_reasons.join(" "),
		},
		{
			key: `${ID}insurance`,
			label: __("Insurance Expiry"),
			width: 136,
			kind: "text",
			sortField: "insurance_expiry",
			value: (r) => (r.insurance_expiry ? formatDay(r.insurance_expiry) : null),
		},
		{
			key: `${ID}last_check`,
			label: __("Last FMCSA Check"),
			width: 150,
			kind: "text",
			sortField: "last_compliance_check",
			value: (r) => (r.last_compliance_check ? formatStamp(r.last_compliance_check) : __("Never")),
		},
		{
			key: `${ID}equipment`,
			label: __("Equipment"),
			width: 140,
			kind: "text",
			value: (r) => r.equipment.join(", "),
		},
		{
			key: `${ID}home_base`,
			label: __("Home Base"),
			width: 130,
			kind: "text",
			sortField: "home_base",
			value: (r) => r.home_base,
		},
		{ key: `${ID}top_lane`, label: __("Top Lane"), width: 200, kind: "text", value: (r) => r.top_lane },
		{
			key: `${ID}loads_90d`,
			label: __("Loads (90 Days)"),
			width: 110,
			align: "right",
			kind: "num",
			sortField: "loads_90d",
			value: (r) => formatNumber(r.loads_90d),
		},
		{
			key: `${ID}on_time`,
			label: __("On-Time %"),
			width: 90,
			align: "right",
			kind: "percent",
			sortField: "on_time_pct",
			value: (r) => (r.on_time_pct === null ? null : formatPercent(r.on_time_pct)),
		},
		{
			key: `${ID}contact`,
			label: __("Dispatch Contact"),
			width: 140,
			kind: "text",
			sortField: "contact_name",
			value: (r) => r.contact_name,
		},
		{ key: `${ID}phone`, label: __("Phone"), width: 130, kind: "mono", value: (r) => r.phone },
	]
}

export const CARRIER_FILTER_FIELDS: FilterField[] = [
	{
		key: "compliance",
		label: __("Compliance"),
		ops: ["Is", "Is Not"],
		input: {
			kind: "multi",
			options: [...STATES],
			labels: Object.fromEntries(STATES.map((k) => [k, COMPLIANCE[k].label])),
		},
	},
	{
		key: "equipment",
		label: __("Equipment"),
		ops: ["Is"],
		input: { kind: "link", doctype: "Equipment Type", titleField: "equipment_name" },
	},
	{ key: "home_base", label: __("Home Base"), ops: ["Is"], input: { kind: "text" } },
	{
		key: "insurance",
		label: __("Insurance Expiry"),
		ops: ["Is"],
		input: { kind: "select", options: Object.keys(INSURANCE), labels: INSURANCE },
	},
	{
		key: "last_check",
		label: __("Last FMCSA Check"),
		ops: ["Is"],
		input: { kind: "select", options: Object.keys(LAST_CHECK), labels: LAST_CHECK },
	},
]

/** Search arguments for `vecto.api.carrier.search`; incomplete conditions are ignored. */
// The state Expiring became Warning (brief 0030): a state saved or stored under the old name reads as the new one.
export const currentState = (s: string): string => (s === "expiring" ? "warning" : s)

/** A carrier-list filter saved before brief 0030 asks for Warning where it said Expiring. */
export function upgradeCarrierFilter(c: Condition): Condition {
	return c.field === "compliance" && Array.isArray(c.value)
		? { ...c, value: [...new Set((c.value as string[]).map(currentState))] }
		: c
}

export function carrierSearchArgs(conditions: Condition[]): Record<string, unknown> {
	const args: Record<string, unknown> = {}
	for (const c of conditions.filter(isComplete)) {
		if (c.field === "compliance") {
			const picked = (c.value as string[]).filter((k): k is ComplianceState => k in COMPLIANCE)
			// Is Not every state leaves none: [] asks the server for no carriers, not all of them.
			args.compliance = c.op === "Is" ? picked : STATES.filter((k) => !picked.includes(k))
		} else if (c.field === "equipment") args.equipment_type = c.value
		else if (c.field === "home_base") args.home_base = c.value
		else if (c.field === "insurance") args.insurance = c.value
		else if (c.field === "last_check") args.last_check = c.value
	}
	return args
}

export const CARRIER_SORTS = [
	{ field: "carrier_name", label: __("Carrier Name") },
	{ field: "compliance", label: __("Compliance") },
	{ field: "insurance_expiry", label: __("Insurance Expiry") },
	{ field: "loads_90d", label: __("Loads (90 Days)") },
	{ field: "last_compliance_check", label: __("Last FMCSA Check") },
]

export const CARRIER_GROUPS = [
	{
		key: "compliance",
		label: __("Compliance"),
		field: "compliance",
		value: (r: CarrierRow) => COMPLIANCE[r.compliance]?.label ?? "",
	},
	{
		key: "home_base",
		label: __("Home Base"),
		field: "home_base",
		value: (r: CarrierRow) => r.home_base || __("No Home Base"),
	},
]
