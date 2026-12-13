import { onBeforeUnmount, onMounted, ref } from "vue"

// The SPA works down to tablet (DECISION_LOG 2026-12-13): below 1024 px the sidebar starts collapsed and side
// panels open over the content. Narrow-screen choices are not saved to the user's layout.
export const NARROW_BELOW = 1024

export function isNarrow(width: number): boolean {
	return width < NARROW_BELOW
}

/** Whether the sidebar shows collapsed: the saved choice on wide screens; on narrow ones, collapsed until opened. */
export function navCollapsed(saved: boolean, narrow: boolean, openedOnNarrow: boolean): boolean {
	return narrow ? !openedOnNarrow : saved
}

/** Reactive `narrow` flag that follows the window width. */
export function useNarrow() {
	const query = `(max-width: ${NARROW_BELOW - 1}px)`
	const narrow = ref(typeof window !== "undefined" && window.matchMedia(query).matches)
	let media: MediaQueryList | null = null
	const update = (event: MediaQueryListEvent) => (narrow.value = event.matches)
	onMounted(() => {
		media = window.matchMedia(query)
		narrow.value = media.matches
		media.addEventListener("change", update)
	})
	onBeforeUnmount(() => media?.removeEventListener("change", update))
	return narrow
}
