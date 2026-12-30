// Change Status flow (ADR-0003): preview with dry_run, then commit with one idempotency key.
// The key is created with the preview and reused on every retry, so a double click acts once.
import { reactive } from "vue"
import { ApiError, post } from "@/api"
import type { TransitionResult } from "@/types"

export type Step = "choose" | "preview" | "done"

type Send = typeof post

export function createStatusChange(load: string, send: Send = post) {
	const state = reactive({
		step: "choose" as Step,
		busy: false,
		preview: null as TransitionResult | null,
		result: null as TransitionResult | null,
		error: null as ApiError | null,
		conflict: "", // LOAD_CHANGED: someone changed the load first (board 38); pick again
		key: "",
	})

	// LOAD_CHANGED sends the user back to choosing, with the server's message; other errors stay where they are.
	function fail(e: unknown) {
		const err = e as ApiError
		const changed = err.errors?.find((x) => x.code === "LOAD_CHANGED")
		if (changed) {
			state.conflict = changed.message
			state.step = "choose"
			state.key = ""
		} else state.error = err
	}

	// overrideReason: a Carrier Manager's reason to dispatch a carrier that needs a compliance review (brief 0028).
	async function runPreview(toStatus: string, reason?: string, modified?: string, overrideReason?: string) {
		if (state.busy) return
		state.busy = true
		state.error = null
		state.conflict = ""
		try {
			// The preview carries the key its confirm will use, so the audit can show them as one (brief 0048).
			const key = newKey()
			state.preview = await send<TransitionResult>("vecto.api.load.transition", {
				load,
				to_status: toStatus,
				reason,
				modified,
				override_reason: overrideReason,
				dry_run: true,
				idempotency_key: key,
			})
			state.key = key
			state.step = "preview"
		} catch (e) {
			fail(e)
		} finally {
			state.busy = false
		}
	}

	async function confirm(toStatus: string, reason?: string, modified?: string, overrideReason?: string) {
		if (state.busy || !state.key) return
		state.busy = true
		state.error = null
		try {
			state.result = await send<TransitionResult>("vecto.api.load.transition", {
				load,
				to_status: toStatus,
				reason,
				modified,
				override_reason: overrideReason,
				dry_run: false,
				idempotency_key: state.key,
			})
			state.step = "done"
		} catch (e) {
			fail(e)
		} finally {
			state.busy = false
		}
	}

	function back() {
		state.step = "choose"
		state.key = ""
		state.error = null
	}

	return { state, runPreview, confirm, back }
}

function newKey(): string {
	return globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`
}
