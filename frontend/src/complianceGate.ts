// The compliance gate as the SPA shows it (brief 0028, canvas boards 140–148): tender, accept and the move into
// Dispatched check the carrier, asking the registry first when the last check is out of date. The server decides;
// this turns its answer (a refusal, the check it ran, a warning) into one notice above the preview.
import type { ApiError, VectoError } from "@/api"
import { __ } from "@/translate"

export type ComplianceCheck = {
	at: string
	reused: boolean
	ran_now: boolean
	result: "Found" | "Not Found" | "Error"
	message: string | null
}

export type GateReason = { code: string; message: string; field?: string | null }
export type GateError = VectoError & { reasons?: GateReason[] }

/** What the gate returns beside a write's own result. */
export type GateResult = { compliance_check?: ComplianceCheck | null; warnings?: VectoError[] }

export type GateNotice = {
	tone: "neutral" | "warning" | "danger"
	title: string
	lines: string[]
	next?: string
}

/** Refusals the dialogs show as a notice instead of the generic error box. */
export const GATE_CODES = ["CARRIER_BLOCKED", "COMPLIANCE_REVIEW", "OVERRIDE_NOT_PERMITTED"]

// Who may override a compliance review (brief 0022); the server checks again.
const OVERRIDE_ROLES = ["Carrier Manager", "TMS Admin", "System Manager"]

export function canOverrideCompliance(roles: readonly string[] | undefined): boolean {
	return OVERRIDE_ROLES.some((r) => (roles ?? []).includes(r))
}

/** The gate's refusal in an API error, or null when the error is something else. */
export function gateError(error: ApiError | null | undefined): GateError | null {
	return (error?.errors?.find((e) => GATE_CODES.includes(e.code)) as GateError | undefined) ?? null
}

/** A review the user could override with a reason (the field is shown only to those who may). */
export function needsOverride(error: ApiError | null | undefined): boolean {
	return gateError(error)?.code === "COMPLIANCE_REVIEW"
}

/** The notice for a refusal. `field`: this dialog has an override reason field (tender, dispatch); without one
 * (accept) the server's hint says what to do. */
export function refusalNotice(error: GateError, { canOverride = false, field = false } = {}): GateNotice {
	const reasons = (error.reasons ?? []).map((r) => r.message)
	if (error.code === "CARRIER_BLOCKED")
		return {
			tone: "danger",
			title: error.message,
			lines: [__("Required by law or marked Do Not Use, so no one can override this.")],
			next: error.hint || __("Choose another carrier."),
		}
	if (error.code === "OVERRIDE_NOT_PERMITTED")
		return {
			tone: "danger",
			title: error.message,
			lines: [],
			next: __("Ask a Carrier Manager or TMS Admin."),
		}
	return {
		tone: "warning",
		title: __("Needs a Compliance Review"),
		lines: reasons.length ? reasons : [error.message],
		next: !field
			? error.hint || undefined
			: canOverride
				? __("Add an override reason, then preview again. It is saved with the change.")
				: __(
						"Only a Carrier Manager or TMS Admin can go ahead, with a reason. Ask one, or choose another carrier.",
					),
	}
}

/** The notice for an allowed write: the check the gate just ran, or the warning that the last one is old. */
export function resultNotice(write: object | null | undefined): GateNotice | null {
	const result = write as GateResult | null | undefined // any write result: the gate's keys are optional
	const check = result?.compliance_check
	if (check)
		return {
			tone: "neutral",
			title: check.reused ? __("Recent Registry Check Reused") : __("Registry Checked Just Now"),
			lines: [check.message ?? ""].filter(Boolean),
			next: __("Confirm saves this check to the carrier."),
		}
	const warning = result?.warnings?.[0]
	if (warning) return { tone: "warning", title: warning.message, lines: [], next: warning.hint ?? undefined }
	return null
}
