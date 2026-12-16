import {
	computed,
	inject,
	onScopeDispose,
	provide,
	shallowReactive,
	shallowRef,
	watch,
	type ComputedRef,
	type InjectionKey,
} from "vue"
import { ApiError, get } from "@/api"

// The data layer blocks fetch through (ADR-0010 §1, brief 0024): one request per method and arguments at a time,
// cached for the page's life, retried once on a network error and aborted when nobody waits for it any more.
type Args = Record<string, unknown>
type Entry = {
	method: string
	args: Args
	users: number
	controller: AbortController | null
	state: { data: unknown; error: ApiError | null; loading: boolean }
}
export type DataLayer = {
	acquire(method: string, args: Args): Entry
	release(entry: Entry): void
	refresh(entry: Entry): void
	/** Read everything on the page again. Data no block shows any more is dropped instead. */
	refreshAll(): void
	/** Some block on the page reads through the layer. */
	inUse: ComputedRef<boolean>
	loading: ComputedRef<boolean>
	clear(): void
}

const LAYER: InjectionKey<DataLayer> = Symbol("vecto data layer")
const DENIED: InjectionKey<() => void> = Symbol("vecto block denied")

const keyOf = (method: string, args: Args) =>
	JSON.stringify([method, Object.entries(args).sort(([a], [b]) => (a < b ? -1 : 1))])

/** fetch rejects with a TypeError when the network fails; the server's own answers are ApiErrors, never retried. */
async function getWithRetry(method: string, args: Args, signal: AbortSignal): Promise<unknown> {
	try {
		return await get(method, args, signal)
	} catch (e) {
		if (!(e instanceof TypeError) || signal.aborted) throw e
		return get(method, args, signal)
	}
}

export function createDataLayer(): DataLayer {
	const entries = shallowReactive(new Map<string, Entry>())

	async function run(entry: Entry) {
		const controller = new AbortController()
		entry.controller = controller
		entry.state.loading = true
		let data: unknown = null
		let error: ApiError | null = null
		try {
			data = await getWithRetry(entry.method, entry.args, controller.signal)
		} catch (e) {
			error = e instanceof ApiError ? e : new ApiError([{ code: "LOAD_FAILED", message: String(e) }])
		}
		if (controller.signal.aborted) return
		// An error replaces the data: a record the user may no longer read doesn't stay on screen.
		Object.assign(entry.state, { data, error, loading: false })
		entry.controller = null
	}

	function forget(entry: Entry) {
		entry.controller?.abort()
		const key = keyOf(entry.method, entry.args)
		if (entries.get(key) === entry) entries.delete(key)
	}

	return {
		acquire(method, args) {
			const key = keyOf(method, args)
			let entry = entries.get(key)
			if (!entry) {
				entry = {
					method,
					args,
					users: 0,
					controller: null,
					state: shallowReactive({ data: null, error: null, loading: false }),
				}
				entries.set(key, entry)
				run(entry)
			}
			entry.users += 1
			return entry
		},
		release(entry) {
			entry.users -= 1
			// Loaded data stays cached; an unfinished or failed request starts over next time.
			if (!entry.users && (entry.state.loading || entry.state.error)) forget(entry)
		},
		refresh(entry) {
			if (!entry.state.loading) run(entry)
		},
		refreshAll() {
			for (const entry of [...entries.values()]) {
				if (!entry.users) forget(entry)
				else if (!entry.state.loading) run(entry)
			}
		},
		inUse: computed(() => entries.size > 0),
		loading: computed(() => [...entries.values()].some((e) => e.state.loading)),
		clear() {
			for (const entry of [...entries.values()]) forget(entry)
		},
	}
}

/** One layer per page: SpacePage provides it and clears it when another page opens. */
export function provideDataLayer(): DataLayer {
	const layer = createDataLayer()
	provide(LAYER, layer)
	onScopeDispose(() => layer.clear())
	return layer
}

/** For BlockHost: called when a component inside reads something the user may not. */
export function provideDenied(onDenied: () => void): void {
	provide(DENIED, onDenied)
}

export type BlockData<T> = {
	data: ComputedRef<T | null>
	error: ComputedRef<ApiError | null>
	loading: ComputedRef<boolean>
	refresh: () => void
}

/**
 * Read a tool's result in a block. `args` is a getter: null means nothing to read yet, and a change reads the new
 * arguments. A PermissionError turns the whole block into "No Access"; other errors are the component's to show.
 */
export function useBlockData<T>(method: string, args: () => Args | null): BlockData<T> {
	const shared = inject(LAYER, null)
	const layer = shared ?? createDataLayer()
	const denied = inject(DENIED, null)
	const entry = shallowRef<Entry | null>(null)

	watch(
		() => {
			const value = args()
			return value && keyOf(method, value)
		},
		() => {
			const before = entry.value
			const value = args()
			entry.value = value ? layer.acquire(method, value) : null
			if (before) layer.release(before)
		},
		{ immediate: true },
	)
	onScopeDispose(() => {
		if (entry.value) layer.release(entry.value)
	})

	const error = computed(() => entry.value?.state.error ?? null)
	watch(error, (e) => e?.errors.some((x) => x.code === "PermissionError") && denied?.(), { immediate: true })
	return {
		data: computed(() => (entry.value?.state.data ?? null) as T | null),
		error,
		loading: computed(() => entry.value?.state.loading ?? false),
		refresh: () => entry.value && layer.refresh(entry.value),
	}
}
