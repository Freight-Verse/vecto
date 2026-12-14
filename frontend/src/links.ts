// Link behaviour shared by the SPA: anything that opens a record can open in a new tab the usual ways
// (⌘/Ctrl-click, Shift-click, middle-click, right-click → Open in New Tab).

/** True when the browser convention says "don't navigate here, open elsewhere". */
export function wantsNewTab(event: MouseEvent): boolean {
	return event.metaKey || event.ctrlKey || event.shiftKey || event.button === 1
}

export function openInNewTab(href: string) {
	window.open(href, "_blank", "noopener")
}

export function absoluteUrl(href: string): string {
	return new URL(href, window.location.origin).toString()
}

export async function copyLink(href: string) {
	await navigator.clipboard?.writeText(absoluteUrl(href))
}
