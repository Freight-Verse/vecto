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
	const body = () => ({ version: LAYOUT_VERSION, ...JSON.parse(JSON.stringify(state.value)) })

	function apply(resolved: ResolvedLayout) {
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

	return { state, ready, load, reset, locked: (path: string) => isLocked(lockedPaths.value, path) }
}
