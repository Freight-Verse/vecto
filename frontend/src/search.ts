import { onScopeDispose, ref, shallowRef, watch, type Ref } from "vue"
import type { RouteLocationRaw } from "vue-router"
import { ApiError, get } from "@/api"
import { statusTone, type Tone } from "@/list/tones"
import { COMPLIANCE } from "@/modules/carriers"
import { __ } from "@/translate"
import type { ComplianceState } from "@/types"

// Search Everything (brief 0026): records from the server, and the rows the palette shows for them.
export type SearchKind = "load" | "carrier" | "customer"
export type SearchItem = {
	id: string
	title: string
	subtitle: string | null
	note: string | null
	tone: string | null
}
export type SearchGroup = { type: SearchKind; items: SearchItem[]; total: number }

/** One row of the palette: a record, "See all", an action or a page. */
export type Entry = {
	key: string
	kind: string // shown as text at the left: Load, Action, Page…
	label: string
	detail?: string | null
	note?: string | null
	tone?: Tone // the note is a status badge
	to?: RouteLocationRaw // a real link
	run?: () => void
}

export const MIN_QUERY = 2
export const DEBOUNCE_MS = 200

const KINDS: Record<
	SearchKind,
	{ label: string; list: string; seeAll: string; to: (i: SearchItem) => RouteLocationRaw }
> = {
	load: {
		label: __("Load"),
		list: "loads",
		seeAll: __("See all {0} loads"),
		to: (i) => ({ name: "load", params: { loadRef: i.title } }),
	},
	carrier: {
		label: __("Carrier"),
		list: "carriers",
		seeAll: __("See all {0} carriers"),
		to: (i) => ({ name: "carrier", params: { carrierId: i.id } }),
	},
	customer: {
		label: __("Customer"),
		list: "customers",
		seeAll: __("See all {0} customers"),
		to: (i) => ({ name: "customer", params: { customerId: i.id } }),
	},
}

function badge(kind: SearchKind, item: SearchItem): Pick<Entry, "note" | "tone"> {
	if (kind === "load") return { note: item.note && __(item.note), tone: statusTone(item.tone) }
	const state = kind === "carrier" ? COMPLIANCE[item.note as ComplianceState] : undefined
	return state ? { note: state.label, tone: state.tone } : { note: item.note }
}

/** Rows for the server's groups. `all=1` sets the list's saved filters aside for the visit (list/listRoute.ts). */
export function recordEntries(groups: SearchGroup[], query: string): Entry[] {
	return groups.flatMap((group) => {
		const kind = KINDS[group.type]
		const rows: Entry[] = group.items.map((item) => ({
			key: `${group.type}:${item.id}`,
			kind: kind.label,
			label: item.title,
			detail: item.subtitle,
			...badge(group.type, item),
			to: kind.to(item),
		}))
		if (group.total > group.items.length)
			rows.push({
				key: `${group.type}:all`,
				kind: kind.label,
				label: kind.seeAll.replace("{0}", String(group.total)),
				to: { name: kind.list, query: { q: query, all: "1" } },
			})
		return rows
	})
}

/** Actions and pages whose label contains the text. */
export function matching(entries: Entry[], query: string): Entry[] {
	const text = query.trim().toLowerCase()
	return text ? entries.filter((e) => e.label.toLowerCase().includes(text)) : entries
}

/**
 * Records for `text`: asked 200 ms after the last change. Changing the text drops the old answer and aborts its
 * request at once, so `groups` is always for the current text.
 */
export function useRecordSearch(text: Ref<string>) {
	const groups = shallowRef<SearchGroup[]>([])
	const state = ref<"idle" | "loading" | "ready" | "error">("idle")
	const error = shallowRef<ApiError | null>(null)
	let timer: ReturnType<typeof setTimeout> | undefined
	let request: AbortController | null = null

	function stop() {
		clearTimeout(timer)
		request?.abort()
		request = null
	}

	function start(delay: number) {
		stop()
		groups.value = []
		error.value = null
		const query = text.value.trim()
		state.value = query.length < MIN_QUERY ? "idle" : "loading"
		if (state.value === "loading") timer = setTimeout(() => ask(query), delay)
	}

	async function ask(query: string) {
		const mine = (request = new AbortController())
		try {
			const found = await get<{ groups: SearchGroup[] }>(
				"vecto.api.search.everything",
				{ query },
				mine.signal,
			)
			if (request !== mine) return
			groups.value = found.groups
			state.value = "ready"
		} catch (e) {
			if (request !== mine) return
			error.value = e instanceof ApiError ? e : new ApiError([{ code: "SEARCH_FAILED", message: String(e) }])
			state.value = "error"
		}
	}

	// Sync: a key pressed right after the text must already see the search as pending.
	watch(
		() => text.value.trim(),
		() => start(DEBOUNCE_MS),
		{ flush: "sync" },
	)
	onScopeDispose(stop)
	return { groups, state, error, retry: () => start(0) }
}
