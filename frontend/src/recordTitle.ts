import { onBeforeUnmount, ref, watch, type Ref } from "vue"

// The open record's title for the breadcrumb (board 82: Operations / Facilities / Acme DC). A record page sets it while
// it is mounted; the shell shows it after the page's sidebar item.
export const recordTitle = ref<{ path: string; title: string } | null>(null)

/** Show `title` in the breadcrumb while the calling page is mounted and on `path`. */
export function useRecordTitle(title: Ref<string | null | undefined>, path: () => string) {
	// The path too: the same page can move to another URL without being mounted again (a Space URL).
	watch(
		() => [title.value, path()] as const,
		([value, at]) => (recordTitle.value = value ? { path: at, title: value } : null),
		{ immediate: true },
	)
	onBeforeUnmount(() => (recordTitle.value = null))
}
