// Facility Form editing (brief 0035): a draft of the facility's fields and contacts (the shared record draft), plus
// its week of hours, and the changes they make. Save previews with vecto.api.facility.update, then commits with one
// key (createRecordSave).
import { createRecordSave } from "@/loadEdit"
import { DAYS, weekRows } from "@/modules/facilities"
import {
	draftChanges,
	draftOf,
	emptyRow,
	type DraftRow,
	type DraftShape,
	type RecordDraft,
} from "@/recordDraft"
import type { FacilityDetail, FacilityHours } from "@/types"

export const HOURS_FIELDS = ["receiving_from", "receiving_to", "shipping_from", "shipping_to"] as const
export const CONTACT_FIELDS = ["contact_name", "role", "phone", "email"] as const
export const FACILITY_SHAPE: DraftShape = {
	fields: [
		"location_name",
		"location_type",
		"shipper",
		"address_line_1",
		"city",
		"state",
		"zip_code",
		"time_zone",
		"latitude",
		"longitude",
		"holiday_list",
		"pickup_appointments",
		"delivery_appointments",
		"booking_method",
		"booking_notice_hours",
		"free_time_minutes",
		"late_after_minutes",
		"dock_notes",
	],
	tables: { contacts: CONTACT_FIELDS },
}

export type FacilityDraft = RecordDraft & { hours: FacilityHours[] } // seven rows, Monday first; empty is closed

export function facilityDraft(f: FacilityDetail): FacilityDraft {
	// The form edits the customer link as `shipper`, the DocType's field.
	const record = { ...f, shipper: f.customer } as unknown as Record<string, unknown>
	return { ...draftOf(record, FACILITY_SHAPE), hours: weekRows(f.hours).map((r) => ({ ...r })) }
}

export const newContact = (): DraftRow => emptyRow(CONTACT_FIELDS)

const time = (v: string | null | undefined) => (v ? v.slice(0, 5) : null)
const isOpen = (r: FacilityHours) => HOURS_FIELDS.some((f) => r[f])

/** The hours rows to send: open days only (a closed day has no row), keeping each stored row's `name`. */
export function hoursPayload(hours: FacilityHours[]): Record<string, unknown>[] {
	return hours.filter(isOpen).map((r) => ({
		...(r.name ? { name: r.name } : {}),
		day: r.day,
		...Object.fromEntries(HOURS_FIELDS.map((f) => [f, time(r[f])])),
	}))
}

export function hoursChanged(a: FacilityHours[], b: FacilityHours[]): boolean {
	return DAYS.some((_d, i) => HOURS_FIELDS.some((f) => time(a[i]?.[f]) !== time(b[i]?.[f])))
}

/** The `changes` for vecto.api.facility.update: changed fields, and the full list for contacts or hours. */
export function facilityChanges(original: FacilityDraft, draft: FacilityDraft): Record<string, unknown> {
	const changes = draftChanges(original, draft, FACILITY_SHAPE)
	if (hoursChanged(original.hours, draft.hours)) changes.hours = hoursPayload(draft.hours)
	return changes
}

export function createFacilitySave(facility: string) {
	return createRecordSave("vecto.api.facility.update", { facility_id: facility }, "FACILITY_CHANGED")
}
