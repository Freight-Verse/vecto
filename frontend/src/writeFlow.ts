// Any Vecto write tool from the SPA (ADR-0003): preview with dry_run, then commit with one idempotency key made with
// the preview, reused on retries, so a double click or a lost answer acts once. Change Status (statusChange.ts) and
// Save (loadEdit.ts) follow the same pattern; this one serves Tender and Dispatch (brief 0017).
import { reactive } from "vue"
import { ApiError, post } from "@/api"

export type PreviewChange = {
	doctype: string
	name: string | null
	field: string
	from: unknown
	to: unknown
}
export type WriteResult = {
	ok: boolean
	preview?: { changes: PreviewChange[] } | null
	[key: string]: unknown
}

// Commits whose answer never came (the network, not a refusal), by tool and values: they may have been written. A
// later preview of the same values, in this flow or a dialog opened again, reuses the key, so confirming replays on the
// server instead of writing twice. Cleared once a commit with that key answers.
const uncertainKeys = new Map<string, string>()
const requestId = (method: string, args: Record<string, unknown>) => `${method} ${JSON.stringify(args)}`

export function createWriteFlow(method: string, send: typeof post = post) {
	const state = reactive({
		step: "input" as "input" | "preview" | "done",
		busy: false,
		preview: null as WriteResult | null,
		result: null as WriteResult | null,
		error: null as ApiError | null,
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
			const preview = await send<WriteResult>(method, { ...args, dry_run: true })
			if (!valid(preview)) throw new Error("The server's preview couldn't be read. Try again.")
			state.preview = preview
			state.args = args
			state.key =
				uncertainKeys.get(requestId(method, args)) ??
				globalThis.crypto?.randomUUID?.() ??
				`${Date.now()}-${Math.random()}`
			state.step = "preview"
		} catch (e) {
			state.error = e as ApiError
		} finally {
			state.busy = false
		}
	}

	async function confirm() {
		if (state.busy || !state.key) return
		state.busy = true
		state.error = null
		try {
			const result = await send<WriteResult>(method, {
				...state.args,
				dry_run: false,
				idempotency_key: state.key,
			})
			if (!valid(result)) throw new Error("The server's answer couldn't be read; it may have been saved.")
			state.result = result
			uncertainKeys.delete(requestId(method, state.args))
			state.step = "done"
		} catch (e) {
			// Not a refusal: it may have been written. A refusal wrote nothing, so a new key is fine.
			if (!(e instanceof ApiError)) uncertainKeys.set(requestId(method, state.args), state.key)
			else uncertainKeys.delete(requestId(method, state.args))
			state.error = e as ApiError
		} finally {
			state.busy = false
		}
	}

	function back() {
		state.step = "input"
		state.key = "" // a lost answer's key is in uncertainKeys, for the next preview of the same values
		state.error = null
	}

	return { state, runPreview, confirm, back }
}
