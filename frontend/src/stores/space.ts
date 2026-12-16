import { defineStore } from "pinia"
import { ApiError, get } from "@/api"
import type { Space, SpacePage } from "@/types"

// The Space the sidebar and pages come from (ADR-0010, brief 0023). Loaded once per session; nothing is hard-coded.
export const useSpace = defineStore("space", {
	state: () => ({ space: null as Space | null, error: null as ApiError | null, loading: false }),
	getters: {
		/** A page by its Space path slug or by an older URL it keeps (/loads). */
		page:
			(state) =>
			(ref: { slug?: string; legacyPath?: string }): SpacePage | undefined =>
				state.space?.pages.find((p) => (ref.slug ? p.slug === ref.slug : p.legacy_path === ref.legacyPath)),
	},
	actions: {
		async load(spaceId = "vecto", force = false) {
			if ((this.space?.id === spaceId && !force) || this.loading) return
			this.loading = true
			this.error = null
			try {
				this.space = await get<Space>("vecto.api.ui.space", { space: spaceId })
			} catch (e) {
				this.error = e instanceof ApiError ? e : new ApiError([{ code: "LOAD_FAILED", message: String(e) }])
			} finally {
				this.loading = false
			}
		},
	},
})
