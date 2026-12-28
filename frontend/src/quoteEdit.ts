// Quote editing (brief 0041 part 3a): a draft of the quote's fields and charges (the shared record draft) and the
// changes they make. Save previews with vecto.api.quote.save, then commits with one key (createRecordSave); the
// pricing panel reads the server's totals for the draft with a quiet dry run of the same save.
import { post } from "@/api"
import { createRecordSave } from "@/loadEdit"
import type { QuoteDetail } from "@/modules/quotes"
import {
	draftChanges,
	draftOf,
	emptyRow,
	type DraftRow,
	type DraftShape,
	type RecordDraft,
} from "@/recordDraft"

export const CHARGE_FIELDS = [
	"accessorial",
	"description",
	"quantity",
	"rate",
	"carrier_rate",
	"billable_to",
] as const
export const QUOTE_SHAPE: DraftShape = {
	fields: [
		"shipper",
		"contact",
		"carrier",
		"origin",
		"destination",
		"equipment_type",
		"load_type",
		"pickup_date",
		"weight",
		"weight_uom",
		"pieces",
		"miles",
		"commodity",
		"price_source",
		"quoted_sell_rate",
		"quoted_buy_rate",
		"valid_until",
		"notes",
	],
	tables: { accessorials: CHARGE_FIELDS },
}

export function quoteDraft(q: QuoteDetail): RecordDraft {
	return draftOf(q as unknown as Record<string, unknown>, QUOTE_SHAPE)
}

export function quoteChanges(original: RecordDraft, draft: RecordDraft): Record<string, unknown> {
	return draftChanges(original, draft, QUOTE_SHAPE)
}

/** The values to send: the changes, plus a price source picked in this draft while the draft still uses it, even when
 * its name is the saved one (Contract again, on a new lane), so the server checks the rates against that source. */
export function withPick(
	changes: Record<string, unknown>,
	pick: string | null,
	draftSource: unknown,
): Record<string, unknown> {
	return pick && draftSource === pick ? { ...changes, price_source: pick } : { ...changes }
}

/** Your unsaved edits on top of the latest version (Load Latest): an edit is kept only where the latest still has
 * the value you started from; where someone else changed it too, theirs is kept and the field is listed in
 * `dropped`. A charge table counts as one value. */
export function rebase(
	before: RecordDraft,
	mine: RecordDraft,
	latest: RecordDraft,
): { draft: RecordDraft; dropped: string[] } {
	const edits = quoteChanges(before, mine)
	const theirs = quoteChanges(before, latest)
	const draft: RecordDraft = JSON.parse(JSON.stringify(latest))
	const dropped: string[] = []
	for (const field of Object.keys(edits)) {
		if (field in theirs) {
			dropped.push(field)
			continue
		}
		if (field in mine.tables) draft.tables[field] = JSON.parse(JSON.stringify(mine.tables[field]))
		else draft.fields[field] = mine.fields[field]
	}
	return { draft, dropped }
}

export function newCharge(): DraftRow {
	// Billable To stays empty, so the charge code's own side applies (the server fills it); the user can still pick.
	return { ...emptyRow(CHARGE_FIELDS), quantity: 1 }
}

/** vecto.api.quote.save takes the changes as `values`, and the quote as `name`. */
function sendSave<T>(method: string, args: Record<string, unknown> = {}): Promise<T> {
	const { changes, ...rest } = args
	return post<T>(method, { ...rest, values: changes })
}

export function createQuoteSave(name: string) {
	return createRecordSave("vecto.api.quote.save", { name }, "RECORD_CHANGED", sendSave)
}

export type QuoteSaveResult = {
	ok: boolean
	quote?: QuoteDetail
	preview?: { changes: unknown[]; money?: unknown } | null
	errors: { code: string; message: string; field?: string | null }[]
}

/** The server's totals for the draft, without saving: a dry run of the same save. Throws ApiError when refused. */
export function estimate(name: string, changes: Record<string, unknown>, modified: string) {
	return post<QuoteSaveResult>("vecto.api.quote.save", { name, values: changes, modified, dry_run: true })
}
