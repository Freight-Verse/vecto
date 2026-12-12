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
		key: "",
	})

	async function runPreview(toStatus: string, reason?: string) {
		if (state.busy) return
		state.busy = true
		state.error = null
		try {
			state.preview = await send<TransitionResult>("vecto.api.load.transition", {
				load,
				to_status: toStatus,
				reason,
				dry_run: true,
			})
			state.key = newKey()
			state.step = "preview"
		} catch (e) {
			state.error = e as ApiError
		} finally {
			state.busy = false
		}
	}

	async function confirm(toStatus: string, reason?: string) {
		if (state.busy || !state.key) return
		state.busy = true
		state.error = null
		try {
			state.result = await send<TransitionResult>("vecto.api.load.transition", {
				load,
				to_status: toStatus,
				reason,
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

	return { state, runPreview, confirm }
}

function newKey(): string {
	return globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`
}
