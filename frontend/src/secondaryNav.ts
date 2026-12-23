import { onBeforeUnmount, onMounted, ref } from "vue"

// A page with its own sidebar (Settings' sections, board 29) folds the app sidebar to the icon rail while it is
// shown, so two full sidebars never stand side by side. Not saved: the user's layout keeps their choice, and the
// toggle opens the full sidebar for this visit (`peek`).
export const secondaryNav = ref(0)
export const peek = ref(false)

/** Call from a page that draws its own sidebar. */
export function useSecondaryNav() {
	onMounted(() => {
		secondaryNav.value += 1
		peek.value = false
	})
	onBeforeUnmount(() => {
		secondaryNav.value = Math.max(0, secondaryNav.value - 1)
		if (!secondaryNav.value) peek.value = false
	})
}

/** Whether the app sidebar shows as the rail on a wide screen: the user's choice, or folded under a page sidebar. */
export function railed(saved: boolean, pageSidebars: number, peeking: boolean): boolean {
	return saved || (pageSidebars > 0 && !peeking)
}
