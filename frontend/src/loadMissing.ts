// What a load still lacks for its next step (brief 0032, boards 199–201). The server works the items out
// (vecto.api.load.get → missing); this module only words the summary and says where each fix goes.
import { __ } from "@/translate"

export type MissingSeverity = "danger" | "warning"
export type MissingTab = "details" | "tender" | "billing"
export type MissingAction = "tender" | "dispatch" | "carrier" | "invoice" | "bill" | "pod" | "stop_time"
export type MissingFix = {
	tab: MissingTab
	action: MissingAction | null
	carrier: string | null
	stop: string | null // the Load Stop Detail, for stop_time
}
export type MissingItem = {
	code: string
	severity: MissingSeverity
	message: string
	detail: string | null
	fix: MissingFix
}
export type Missing = { next_category: string | null; items: MissingItem[]; count: number }

/** The worst severity, or null when nothing is missing. */
export function worst(missing: Missing | null | undefined): MissingSeverity | null {
	const items = missing?.items ?? []
	if (items.some((i) => i.severity === "danger")) return "danger"
	return items.length ? "warning" : null
}

export function missingTitle(missing: Missing): string {
	return missing.next_category ? __("Missing for {0}", [__(missing.next_category)]) : __("Missing")
}

export function severityWord(severity: MissingSeverity): string {
	return severity === "danger" ? __("Danger") : __("Warning")
}

const TAB_LABELS: Record<MissingTab, string> = {
	details: __("Open Details"),
	tender: __("Open Tender and Dispatch"),
	billing: __("Open Billing"),
}

/** The button names the fix (board 200). */
export function fixLabel(fix: MissingFix): string {
	switch (fix.action) {
		case "tender":
			return __("Tender")
		case "dispatch":
			return __("Dispatch")
		case "carrier":
			return __("Open Carrier")
		case "invoice":
			return __("Create Invoice")
		case "bill":
			return __("Create Carrier Bill")
		case "pod":
			return __("Mark POD Received")
		case "stop_time":
			return __("Record Actual Time")
		default:
			return TAB_LABELS[fix.tab]
	}
}

/** The section of the tab that the fix lands on, by its heading id; the first control in it gets the focus. */
const SECTIONS: Record<MissingAction, string> = {
	tender: "carrier-options",
	dispatch: "dispatch",
	carrier: "",
	invoice: "billing-customer",
	bill: "billing-carrier",
	pod: "",
	stop_time: "",
}

export function fixSection(fix: MissingFix): string | null {
	return (fix.action && SECTIONS[fix.action]) || null
}

/** Where a fix goes from outside the load page (the Load Preview): the load page (?fix starts it there) or the
 * carrier. */
export function fixRoute(fix: MissingFix, loadRef: string) {
	if (fix.action === "carrier" && fix.carrier) return { name: "carrier", params: { carrierId: fix.carrier } }
	return {
		name: "load",
		params: { loadRef, tab: fix.tab === "details" ? undefined : fix.tab },
		...(fix.action && { query: { fix: fix.action, ...(fix.stop && { stop: fix.stop }) } }),
	}
}

/** The status the "not dispatched" fix moves to: the first allowed one in the Dispatched category (#241). */
export function dispatchMove(transitions: { status: string; category: string }[]): string | null {
	return transitions.find((t) => t.category === "Dispatched")?.status ?? null
}
