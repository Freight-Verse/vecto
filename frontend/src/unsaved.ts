// Unsaved edits on the page (brief 0039, board 213a): a reload offered by "Vecto was updated" says what it would
// discard. A screen registers what it holds; the entry goes when the screen does.
import { onScopeDispose, reactive, watch } from "vue"
import { __ } from "@/translate"

export type Unsaved = { label: string; count: number }
const entries = reactive(new Map<symbol, Unsaved>())

/** `source` returns what is unsaved now (e.g. "Load L-00042" and 2 fields), or null when nothing is. */
export function useUnsaved(source: () => Unsaved | null) {
	const key = Symbol("unsaved")
	watch(
		source,
		(value) => {
			if (value && value.count > 0) entries.set(key, value)
			else entries.delete(key)
		},
		{ immediate: true },
	)
	onScopeDispose(() => entries.delete(key))
}

/** "Load L-00042 has 2 unsaved fields", one line for every screen holding edits; null when none. */
export function unsavedSummary(): string | null {
	const parts = [...entries.values()].map((u) =>
		u.count === 1
			? __("{0} has 1 unsaved field", [u.label])
			: __("{0} has {1} unsaved fields", [u.label, u.count]),
	)
	return parts.length ? parts.join("; ") : null
}
