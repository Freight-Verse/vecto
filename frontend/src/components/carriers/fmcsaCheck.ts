// The FMCSA check on the Carrier form and Look Up in New Carrier (brief 0027 part 2, canvas board 27). The server
// decides compliance; this only shows what a check found and what it changed.
import { formatDay, formatStamp } from "@/list/format"
import type { Tone } from "@/list/tones"
import { COMPLIANCE, currentState } from "@/modules/carriers"
import { __ } from "@/translate"
import type { CarrierDetail, ComplianceState, RegistryCheckRow } from "@/types"

export const CHECK_METHOD = "vecto.api.carrier.compliance_check"
export const LOOKUP_METHOD = "vecto.api.carrier.registry_lookup"

const FIELD_LABELS: Record<string, string> = {
	authority_status: __("Operating Authority"),
	safety_rating: __("Safety Rating"),
	out_of_service: __("Out of Service"),
	allowed_to_operate: __("Allowed to Operate"),
	last_compliance_check: __("Last FMCSA Check"),
	compliance_region: __("Compliance Region"),
}

export function checkFieldLabel(field: string): string {
	return FIELD_LABELS[field] ?? field
}

/** A registry value as text: checks read Yes or No, dates as days. */
export function checkValue(field: string, value: unknown): string {
	if (value === null || value === undefined || value === "") return "—"
	if (field === "out_of_service") return value ? __("Yes") : __("No")
	if (field === "last_compliance_check") return formatStamp(String(value))
	return __(String(value))
}

export type PanelState = "not_configured" | "never" | "error" | "checked"

/** What the FMCSA panel shows: no key yet, never checked, the last check failed, or the last result. */
export function panelState(carrier: CarrierDetail): PanelState {
	const c = carrier.compliance_detail
	if (!c.last_check) return c.registry_configured ? "never" : "not_configured"
	return c.last_check.result === "Error" ? "error" : "checked"
}

export type CheckTile = { id: string; label: string; value: string; note: string; tone: Tone }

/** The four registry facts on the panel. Before any Found check they read Not Checked. */
export function registryTiles(carrier: CarrierDetail): CheckTile[] {
	const last = lastFound(carrier.compliance_detail.history)
	const from = last ? __("From {0}, {1}", [last.source, formatDay(last.checked_at)]) : __("Not checked yet")
	const checked = !!last
	return [
		{
			id: "allowed",
			label: __("Allowed to Operate"),
			value: __(carrier.allowed_to_operate),
			note: from,
			tone: !checked
				? "neutral"
				: carrier.allowed_to_operate === "Yes"
					? "success"
					: carrier.allowed_to_operate === "No"
						? "danger"
						: "neutral",
		},
		{
			id: "out_of_service",
			label: __("Out-of-Service Orders"),
			value: !checked ? __("Not Checked") : carrier.out_of_service ? __("Out of Service") : __("None"),
			note: from,
			tone: !checked ? "neutral" : carrier.out_of_service ? "danger" : "success",
		},
		{
			id: "authority",
			label: __("Operating Authority"),
			value: __(carrier.authority_status),
			note: checked ? from : __("Entered by hand"),
			tone: carrier.authority_status === "Active" ? "success" : "danger",
		},
		{
			id: "safety",
			label: __("Safety Rating"),
			value: __(carrier.safety_rating),
			note: checked ? from : __("Entered by hand"),
			tone:
				carrier.safety_rating === "Unsatisfactory"
					? "danger"
					: carrier.safety_rating === "Conditional"
						? "warning"
						: "success",
		},
	]
}

function lastFound(history: RegistryCheckRow[]): RegistryCheckRow | undefined {
	return history.find((h) => h.result === "Found")
}

/** Authority and safety on the form: who set them last. */
export function sourceNote(carrier: CarrierDetail): string | null {
	const last = lastFound(carrier.compliance_detail.history)
	return last ? __("From {0}, {1}", [last.source, formatDay(last.checked_at)]) : null
}

export const RESULT: Record<RegistryCheckRow["result"], { label: string; tone: Tone }> = {
	Found: { label: __("Found"), tone: "success" },
	"Not Found": { label: __("Not Found"), tone: "warning" },
	Error: { label: __("Failed"), tone: "danger" },
	Policy: { label: __("Policy"), tone: "neutral" },
}

/** A check that changed the carrier's compliance (board 165): the message, the state change and its tone. */
export function eventLine(row: RegistryCheckRow): { message: string; states: string; tone: Tone } | null {
	const e = row.event
	if (!e) return null
	const before = COMPLIANCE[currentState(e.state_before ?? "") as ComplianceState]
	const after = COMPLIANCE[currentState(e.state_after) as ComplianceState]
	if (!after) return { message: e.message, states: "", tone: "neutral" }
	return {
		message: e.message,
		states: before ? `${before.label} → ${after.label}` : after.label,
		tone: after.tone,
	}
}

/** The Changes column: what this check changed against the Found check before it. */
export function changesText(row: RegistryCheckRow): string {
	if (row.result === "Policy") return row.event?.policy_change ?? __("Policy change")
	if (row.result === "Error") return row.error_message || __("FMCSA didn't answer.")
	if (row.result === "Not Found") return __("No carrier with this number")
	if (row.changes === null) return __("First check")
	if (!row.changes.length) return __("No changes")
	return row.changes
		.map((c) => `${checkFieldLabel(c.field)}: ${checkValue(c.field, c.from)} → ${checkValue(c.field, c.to)}`)
		.join(" · ")
}

// --- Look Up in New Carrier ---------------------------------------------------------------------------------
export type RegistryMatch = {
	dot_number: string
	mc_number: string | null
	legal_name: string | null
	dba_name: string | null
	phone: string | null
	address_line_1: string | null
	city: string | null
	state: string | null
	zip_code: string | null
	allowed_to_operate: boolean | null
	authority_status: string
	safety_rating: string
	out_of_service: boolean
	existing_carrier: { name: string; carrier_name: string } | null
}

/** "MC-123456" or "MC 123456" looks up an MC number; anything else a USDOT number. */
export function lookupQuery(text: string): { id_type: "dot" | "mc"; value: string } | null {
	const value = text.trim()
	if (!value) return null
	return /^mc/i.test(value) ? { id_type: "mc", value } : { id_type: "dot", value }
}

/** A US phone as Vecto stores phones, with the country code: "(217) 555-0100" → "+1-217-555-0100". */
export function phoneWithCountry(phone: string | null): string | null {
	const digits = (phone ?? "").replace(/\D/g, "")
	const local = digits.length === 11 && digits.startsWith("1") ? digits.slice(1) : digits
	if (local.length !== 10) return phone || null
	return `+1-${local.slice(0, 3)}-${local.slice(3, 6)}-${local.slice(6)}`
}

/** The New Carrier fields a match fills; the user reviews them before Create. */
export function matchValues(match: RegistryMatch): Record<string, string | null> {
	return {
		carrier_name: match.legal_name || match.dba_name,
		dot_number: match.dot_number,
		mc_number: match.mc_number ? `MC-${match.mc_number}` : null,
		phone: phoneWithCountry(match.phone),
		address_line_1: match.address_line_1,
		city: match.city,
		state: match.state,
		zip_code: match.zip_code,
	}
}
