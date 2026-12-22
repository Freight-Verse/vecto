// Layout persistence (brief 0009): the server resolves App → Role → User and returns locked paths;
// the SPA saves the user's changes, debounced, and skips saves that change nothing.

export const LAYOUT_VERSION = 1

export type ShellLayout = {
	// folded: the sidebar groups (section names) the user folded (board 196)
	nav: { collapsed: boolean; folded: string[] }
	chat: { open: boolean; fullScreen: boolean; width: number }
}

// Assistant panel width in px: resizable within these bounds (canvas board 04).
export const PANEL_WIDTH = { min: 300, max: 640, default: 384 }

export function clampPanelWidth(width: unknown): number {
	if (typeof width !== "number" || !Number.isFinite(width)) return PANEL_WIDTH.default
	return Math.round(Math.min(PANEL_WIDTH.max, Math.max(PANEL_WIDTH.min, width)))
}

export type ResolvedLayout = {
	page: string
	layout: { version: number } & Record<string, unknown>
	locked_paths: string[]
	locked_by?: string | null
	source: "App" | "Role" | "User" | null
}

export const DEFAULT_SHELL: ShellLayout = {
	nav: { collapsed: false, folded: [] },
	chat: { open: false, fullScreen: false, width: PANEL_WIDTH.default },
}

/** The resolved server layout on top of the built-in defaults; unknown or mistyped keys are ignored. */
export function toShell(layout: Record<string, unknown>): ShellLayout {
	const nav = (layout.nav ?? {}) as Record<string, unknown>
	const chat = (layout.chat ?? {}) as Record<string, unknown>
	const bool = (value: unknown, fallback: boolean) => (typeof value === "boolean" ? value : fallback)
	return {
		nav: {
			collapsed: bool(nav.collapsed, DEFAULT_SHELL.nav.collapsed),
			folded: Array.isArray(nav.folded) ? nav.folded.filter((s): s is string => typeof s === "string") : [],
		},
		chat: {
			open: bool(chat.open, DEFAULT_SHELL.chat.open),
			fullScreen: bool(chat.fullScreen, DEFAULT_SHELL.chat.fullScreen),
			width: clampPanelWidth(chat.width),
		},
	}
}

/** True when `path` or one of its parents is locked. */
export function isLocked(lockedPaths: string[], path: string): boolean {
	return lockedPaths.some((locked) => path === locked || path.startsWith(`${locked}.`))
}

type Send = (layout: Record<string, unknown>) => Promise<unknown>

/** Debounced saver: only the last change within `delay` ms is sent, and only if it differs from the last. */
export function createLayoutSync(send: Send, delay = 1000) {
	let timer: ReturnType<typeof setTimeout> | null = null
	let lastSent = ""
	let pending: Record<string, unknown> | null = null

	async function flush() {
		if (timer) clearTimeout(timer)
		timer = null
		if (!pending) return
		const body = JSON.stringify(pending)
		const layout = pending
		pending = null
		if (body === lastSent) return
		lastSent = body
		try {
			await send(layout)
		} catch {
			lastSent = "" // let the next change retry
		}
	}

	return {
		/** Remember what the server already has, so loading it doesn't trigger a save. */
		baseline(layout: Record<string, unknown>) {
			lastSent = JSON.stringify(layout)
		},
		schedule(layout: Record<string, unknown>) {
			pending = layout
			if (timer) clearTimeout(timer)
			timer = setTimeout(flush, delay)
		},
		cancel() {
			if (timer) clearTimeout(timer)
			timer = null
			pending = null
		},
		flush,
	}
}
