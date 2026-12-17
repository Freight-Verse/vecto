import { ref, watch, type Ref } from "vue"
import { get, post } from "@/api"
import { createLayoutSync, isLocked, LAYOUT_VERSION, type ResolvedLayout } from "@/layoutSync"

// A page's saved layout (brief 0009 service, page key e.g. "load-list"): resolved App → Role → User, locks
// honoured, changes saved per user with a debounce. `normalize` turns whatever is stored into a valid state.
export function usePageLayout<T extends object>(
	page: string,
	normalize: (saved: Partial<T> | undefined) => T,
) {
	const state = ref(normalize(undefined)) as Ref<T>
	const lockedPaths = ref<string[]>([])
	const ready = ref(false)
	const sync = createLayoutSync((layout) => post("vecto.api.layout.save", { page, layout }))
	// Values shown for this visit only (a link's filter): key → what they hide and what they show. Saving keeps the
	// hidden value until the user changes the shown one, which then becomes theirs.
	const once = new Map<string, { saved: unknown; shown: string }>()
	const body = () => {
		const out = { version: LAYOUT_VERSION, ...JSON.parse(JSON.stringify(state.value)) }
		for (const [key, entry] of once) {
			if (JSON.stringify(out[key]) === entry.shown) out[key] = entry.saved
			else once.delete(key)
		}
		return out
	}

	/** Show `patch` now without saving it as the user's layout (e.g. ?category= from Home). */
	function applyOnce(patch: Partial<T>) {
		const current = state.value as Record<string, unknown>
		for (const [key, value] of Object.entries(patch)) {
			const now = JSON.stringify(current[key] ?? null)
			const entry = once.get(key)
			// Still showing an earlier one-off value: what it hides is the user's, not that value.
			const saved = entry?.shown === now ? entry.saved : JSON.parse(now)
			once.set(key, { saved, shown: JSON.stringify(value) })
		}
		state.value = { ...state.value, ...patch }
	}

	function apply(resolved: ResolvedLayout) {
		once.clear()
		const saved: Record<string, unknown> = { ...resolved.layout }
		delete saved.version
		state.value = normalize(saved as Partial<T>)
		lockedPaths.value = resolved.locked_paths
		sync.baseline(body())
	}

	async function load() {
		try {
			apply(await get<ResolvedLayout>("vecto.api.layout.get", { page }))
		} catch {
			// Layout is a convenience: the page works with its defaults.
		}
		ready.value = true
	}

	async function reset() {
		sync.cancel()
		apply(await post<ResolvedLayout>("vecto.api.layout.reset", { page }))
	}

	watch(state, () => ready.value && sync.schedule(body()), { deep: true })

	return {
		state,
		ready,
		load,
		reset,
		applyOnce,
		locked: (path: string) => isLocked(lockedPaths.value, path),
	}
}
