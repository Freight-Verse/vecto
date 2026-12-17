import { __ } from "@/translate"
// App-wide keys (brief 0010). Esc is handled by whatever is open on top; see AppShell.
export type ShortcutAction = "search" | "assistant" | "help"

type Key = { key: string; metaKey: boolean; ctrlKey: boolean; altKey: boolean; target: EventTarget | null }

/** Keys pressed in a field are text, not shortcuts. */
export function typing(target: EventTarget | null): boolean {
	const el = target as HTMLElement | null
	return !!el && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName))
}

export function shortcutFor(event: Key): ShortcutAction | null {
	const mod = event.metaKey || event.ctrlKey
	const key = event.key.toLowerCase()
	if (mod && !event.altKey && key === "k") return "search"
	if (mod && !event.altKey && key === "j") return "assistant"
	if (!mod && !event.altKey && event.key === "?" && !typing(event.target)) return "help"
	return null
}

export const SHORTCUTS: { keys: string; label: string }[] = [
	{ keys: "⌘K", label: __("Search Everything") },
	{ keys: "⌘J", label: __("Vecto AI Assistant") },
	{ keys: "?", label: __("Keyboard Shortcuts") },
	{ keys: "Esc", label: __("Close Menu, Dialog or Panel") },
]
