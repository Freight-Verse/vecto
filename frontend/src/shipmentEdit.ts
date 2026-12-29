// Shipment Order editing (brief 0045): a draft of the order's fields and stops (the shared record draft) and the
// changes they make. Save previews with vecto.api.shipment_order.save, then commits with one key (createRecordSave).
// The server keeps what a save may change: the details and stops before splitting, then the owner and notes.
import { post } from "@/api"
import { createRecordSave } from "@/loadEdit"
import { editableFields, HEADER_FIELDS, type OrderDetail } from "@/modules/shipments"
import {
	draftChanges,
	draftOf,
	emptyRow,
	type DraftRow,
	type DraftShape,
	type RecordDraft,
} from "@/recordDraft"

export const STOP_FIELDS = [
	"stop_type",
	"location",
	"window_start",
	"window_end",
	"weight",
	"pieces",
	"reference",
] as const
export const ORDER_SHAPE: DraftShape = { fields: HEADER_FIELDS, tables: { stops: STOP_FIELDS } }

export function orderDraft(o: OrderDetail): RecordDraft {
	return draftOf(o as unknown as Record<string, unknown>, ORDER_SHAPE)
}

/** The changes to send, kept to what this order's stage lets a save change. */
export function orderChanges(
	original: RecordDraft,
	draft: RecordDraft,
	order: OrderDetail,
): Record<string, unknown> {
	const allowed = editableFields(order)
	const changes = draftChanges(original, draft, ORDER_SHAPE)
	return Object.fromEntries(Object.entries(changes).filter(([k]) => allowed.has(k)))
}

export function newStop(rows: DraftRow[]): DraftRow {
	return { ...emptyRow(STOP_FIELDS), stop_type: rows.length ? "Delivery" : "Pickup", weight: 0, pieces: 0 }
}

/** vecto.api.shipment_order.save takes the changes as `values`, and the order as `name`. */
function sendSave<T>(method: string, args: Record<string, unknown> = {}): Promise<T> {
	const { changes, ...rest } = args
	return post<T>(method, { ...rest, values: changes })
}

export function createOrderSave(name: string) {
	return createRecordSave("vecto.api.shipment_order.save", { name }, "RECORD_CHANGED", sendSave)
}
