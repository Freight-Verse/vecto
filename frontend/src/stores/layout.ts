import { defineStore } from "pinia"
import { get, post } from "@/api"
import {
	DEFAULT_SHELL,
	LAYOUT_VERSION,
	clampPanelWidth,
	createLayoutSync,
	isLocked,
	toShell,
	type ResolvedLayout,
	type ShellLayout,
} from "@/layoutSync"

// The shell's regions (nav, chat) are the layout page "shell". Saved per user on the server (brief 0009).
export const SHELL_PAGE = "shell"

type LayoutState = ShellLayout & {
	lockedPaths: string[]
	lockedBy: string | null
	source: ResolvedLayout["source"]
}

const sync = createLayoutSync((layout) => post("vecto.api.layout.save", { page: SHELL_PAGE, layout }))

export const useLayout = defineStore("layout", {
	state: (): LayoutState => ({
		...structuredClone(DEFAULT_SHELL),
		lockedPaths: [],
		lockedBy: null,
		source: null,
	}),
	getters: {
		locked: (state) => (path: string) => isLocked(state.lockedPaths, path),
		body: (state) => ({
			version: LAYOUT_VERSION,
			nav: { ...state.nav, folded: [...state.nav.folded] },
			chat: { ...state.chat },
		}),
	},
	actions: {
		apply(resolved: ResolvedLayout) {
			const shell = toShell(resolved.layout)
			this.$patch({
				...shell,
				lockedPaths: resolved.locked_paths,
				lockedBy: resolved.locked_by ?? null,
				source: resolved.source,
			})
			sync.baseline(this.body)
		},
		async load() {
			try {
				this.apply(await get<ResolvedLayout>("vecto.api.layout.get", { page: SHELL_PAGE }))
			} catch {
				// Layout is a convenience: the app works with the built-in defaults.
			}
			this.$subscribe(() => sync.schedule(this.body))
		},
		async reset() {
			sync.cancel()
			this.apply(await post<ResolvedLayout>("vecto.api.layout.reset", { page: SHELL_PAGE }))
		},
		/** Change a value unless the role locked it. */
		set(path: "nav.collapsed" | "chat.open" | "chat.fullScreen", value: boolean) {
			if (this.locked(path)) return
			const [region, key] = path.split(".") as ["nav" | "chat", string]
			;(this[region] as unknown as Record<string, boolean>)[key] = value
		},
		/** Fold or open a sidebar group (board 196), unless the role locked it. */
		setFolded(section: string, folded: boolean) {
			if (this.locked("nav.folded")) return
			const rest = this.nav.folded.filter((s) => s !== section)
			this.nav.folded = folded ? [...rest, section] : rest
		},
		setPanelWidth(width: number) {
			if (!this.locked("chat.width")) this.chat.width = clampPanelWidth(width)
		},
	},
})
