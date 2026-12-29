// Claim editing (brief 0044 part 2): a draft of the claim's fields and lines (the shared record draft) and the changes
// they make. Save previews with vecto.api.claim.save, then commits with one key (createRecordSave). The server keeps
// what a save may change: details and lines before filing, then the carrier's dates and notes.
import { post } from "@/api"
import { createRecordSave } from "@/loadEdit"
import type { ClaimDetail } from "@/modules/claims"
import { CARRIER_FIELDS, DETAIL_FIELDS, editableFields } from "@/modules/claims"
import {
	draftChanges,
	draftOf,
	emptyRow,
	type DraftRow,
	type DraftShape,
	type RecordDraft,
} from "@/recordDraft"

export const LINE_FIELDS = ["kind", "description", "amount", "source", "claimed"] as const
export const CLAIM_SHAPE: DraftShape = {
	fields: [...new Set([...DETAIL_FIELDS, ...CARRIER_FIELDS])],
	tables: { lines: LINE_FIELDS },
}

export function claimDraft(c: ClaimDetail): RecordDraft {
	return draftOf(c as unknown as Record<string, unknown>, CLAIM_SHAPE)
}

/** The changes to send, kept to what this claim's stage lets a save change: anything else stays as saved. */
export function claimChanges(
	original: RecordDraft,
	draft: RecordDraft,
	claim: ClaimDetail,
): Record<string, unknown> {
	const allowed = editableFields(claim)
	const changes = draftChanges(original, draft, CLAIM_SHAPE)
	return Object.fromEntries(Object.entries(changes).filter(([k]) => allowed.has(k)))
}

export function newLine(): DraftRow {
	return { ...emptyRow(LINE_FIELDS), kind: "Product", claimed: 1 }
}

/** vecto.api.claim.save takes the changes as `values`, and the claim as `name`. */
function sendSave<T>(method: string, args: Record<string, unknown> = {}): Promise<T> {
	const { changes, ...rest } = args
	return post<T>(method, { ...rest, values: changes })
}

export function createClaimSave(name: string) {
	return createRecordSave("vecto.api.claim.save", { name }, "RECORD_CHANGED", sendSave)
}
