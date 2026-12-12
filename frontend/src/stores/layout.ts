import { defineStore } from "pinia"

// The region contract brief 0009 persists per role and user. 0008 keeps local defaults only.
export type LayoutState = {
	nav: { collapsed: boolean }
	chat: { open: boolean; fullScreen: boolean }
	pages: Record<string, unknown>
}

export const useLayout = defineStore("layout", {
	state: (): LayoutState => ({
		nav: { collapsed: false },
		chat: { open: false, fullScreen: false },
		pages: {},
	}),
})
