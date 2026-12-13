import { onBeforeUnmount, onMounted, ref } from "vue"

// Widths (brief 0010): below 1366 px side panels overlay the content (canvas board 61); below 1024 px the
// sidebar starts collapsed and opens over the content (DECISION_LOG 2026-12-13). Narrow states aren't saved.
export const NARROW_BELOW = 1024
export const SIDEBAR_WIDTH = 216 // = tailwind `w-sidebar`
export const RAIL_WIDTH = 52 // = tailwind `w-rail`
export const OVERLAY_PANELS_BELOW = 1366

export function isNarrow(width: number): boolean {
	return width < NARROW_BELOW
}

/** Whether the sidebar shows collapsed: the saved choice on wide screens; on narrow ones, collapsed until opened. */
export function navCollapsed(saved: boolean, narrow: boolean, openedOnNarrow: boolean): boolean {
	return narrow ? !openedOnNarrow : saved
}

/** Reactive flag for `(max-width: below - 1px)`. */
export function useBelow(below: number) {
	const query = `(max-width: ${below - 1}px)`
	const matches = ref(typeof window !== "undefined" && window.matchMedia(query).matches)
	let media: MediaQueryList | null = null
	const update = (event: MediaQueryListEvent) => (matches.value = event.matches)
	onMounted(() => {
		media = window.matchMedia(query)
		matches.value = media.matches
		media.addEventListener("change", update)
	})
	onBeforeUnmount(() => media?.removeEventListener("change", update))
	return matches
}
