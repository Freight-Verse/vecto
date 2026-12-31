// Any Vecto write tool from the SPA (ADR-0003): preview with dry_run, then commit with one idempotency key made with
// the preview, reused on retries, so a double click or a lost answer acts once. Change Status (statusChange.ts) and
// Save (loadEdit.ts) follow the same pattern; this one serves Tender and Dispatch (brief 0017).
import { reactive } from "vue"
import { ApiError, post } from "@/api"
import { __ } from "@/translate"

export type PreviewChange = {
	doctype: string
	name: string | null
	field: string
	from: unknown
	to: unknown
}
export type WriteResult = {
	ok: boolean
	// notifications: who a confirm would tell, and what (the services' preview()).
	preview?: { changes: PreviewChange[]; notifications?: string[] } | null
	[key: string]: unknown
}

// Only the server's own answer says nothing was written: a tool's ok: false, or Frappe refusing the request (4xx). A
// proxy's 502 or 504, a server error, a lost or unreadable answer: the write may have been saved.
export function refused(e: unknown): boolean {
	if (!(e instanceof ApiError)) return false
	if (e.result) return true
	const status = e.status ?? 0
	return status >= 400 && status < 500 && status !== 408 && status !== 429
}

export function createWriteFlow(method: string, send: typeof post = post) {
	const state = reactive({
		step: "input" as "input" | "preview" | "done",
		busy: false,
		preview: null as WriteResult | null,
		result: null as WriteResult | null,
		error: null as ApiError | null,
		// A confirm's outcome is unknown (see `refused`). Its key then stays for this flow, through Back and new
		// previews, until the server answers for it: the same values replay, changed ones are refused with
		// IDEMPOTENCY_CONFLICT if the first try was saved, and saved if it wasn't. So nothing is written twice.
		uncertain: false,
		key: "",
		args: {} as Record<string, unknown>,
	})
	// A write tool answers {ok: true, …}; anything else isn't a preview or a result to go on from.
	const valid = (r: unknown): r is WriteResult =>
		typeof r === "object" && r !== null && (r as { ok?: unknown }).ok === true

	async function runPreview(args: Record<string, unknown>) {
		if (state.busy) return
		state.busy = true
		state.error = null
		try {
			// The preview carries the key its confirm will use, so the audit can show them as one (brief 0048). A
			// dry run with a key is never replayed: only commits are.
			const key =
				state.uncertain && state.key
					? state.key
					: (globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`)
			const preview = await send<WriteResult>(method, { ...args, dry_run: true, idempotency_key: key })
			if (!valid(preview)) throw new Error(__("The server's preview couldn't be read. Try again."))
			state.preview = preview
			state.args = args
			state.key = key
			state.step = "preview"
		} catch (e) {
			state.error = shown(e, "PREVIEW_FAILED")
		} finally {
			state.busy = false
		}
	}

	async function confirm() {
		if (state.busy || !state.key) return
		state.busy = true
		state.error = null
		const wasUncertain = state.uncertain
		try {
			const result = await send<WriteResult>(method, {
				...state.args,
				dry_run: false,
				idempotency_key: state.key,
			})
			if (!valid(result)) throw new Error(__("The server's answer couldn't be read."))
			state.result = result
			state.uncertain = false
			state.step = "done"
		} catch (e) {
			// A refusal wrote nothing. After an unknown outcome, only the tool's own answer for this key settles it (it
			// would have replayed a saved write): a 403 once the session ended says nothing about the first try.
			state.uncertain = !refused(e) || (wasUncertain && !(e instanceof ApiError && e.result))
			state.error = state.uncertain ? lost(e) : (e as ApiError)
		} finally {
			state.busy = false
		}
	}

	function back() {
		state.step = "input"
		if (!state.uncertain) state.key = ""
		state.error = null
	}

	return { state, runPreview, confirm, back }
}

// Errors the dialog's error box can show: it reads ApiError's list.
function shown(e: unknown, code: string): ApiError {
	return e instanceof ApiError
		? e
		: new ApiError([{ code, message: e instanceof Error ? e.message : String(e) }])
}

function lost(e: unknown): ApiError {
	// Batch dialogs show only the message: it carries the warning, the hint the cause.
	return new ApiError([
		{
			code: "OUTCOME_UNKNOWN",
			message: __(
				"No clear answer came from the server, so it may have been saved. Confirm again here to finish it: it won't be saved twice.",
			),
			hint: e instanceof Error && e.message ? e.message : null,
		},
	])
}
