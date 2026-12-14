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

	async function runPreview(args: Record<string, unknown>) {
		if (state.busy) return
		state.busy = true
		state.error = null
		try {
			state.preview = await send<WriteResult>(method, { ...args, dry_run: true })
			state.args = args
			state.key = globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`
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
			state.result = await send<WriteResult>(method, {
				...state.args,
				dry_run: false,
				idempotency_key: state.key,
			})
			state.step = "done"
		} catch (e) {
			state.error = e as ApiError
		} finally {
			state.busy = false
		}
	}

	function back() {
		state.step = "input"
		state.key = ""
		state.error = null
	}

	return { state, runPreview, confirm, back }
}
