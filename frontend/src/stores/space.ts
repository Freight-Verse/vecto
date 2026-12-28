import { defineStore } from "pinia"
import { ApiError, get } from "@/api"
import type { Space, SpacePage } from "@/types"

// The Space the sidebar and pages come from (ADR-0010, brief 0023). Loaded once per session; nothing is hard-coded.
export const useSpace = defineStore("space", {
	// `wanted` is the Space the latest request asked for: an older answer arriving later never replaces it.
	state: () => ({
		space: null as Space | null,
		error: null as ApiError | null,
		loading: false,
		wanted: null as string | null,
	}),
	getters: {
		/** A page by its Space path slug or by an older URL it keeps (/loads). */
		page:
			(state) =>
			(ref: { slug?: string; legacyPath?: string }): SpacePage | undefined =>
				state.space?.pages.find((p) => (ref.slug ? p.slug === ref.slug : p.legacy_path === ref.legacyPath)),
	},
	actions: {
		async load(spaceId = "vecto", force = false) {
			if (!force && this.loading && this.wanted === spaceId) return
			if (!force && this.space?.id === spaceId) {
				// Back to the Space already loaded: a request for another one still going no longer counts.
				Object.assign(this, { wanted: spaceId, loading: false, error: null })
				return
			}
			this.wanted = spaceId
			this.loading = true
			this.error = null
			try {
				const space = await get<Space>("vecto.api.ui.space", { space: spaceId })
				if (this.wanted === spaceId) this.space = space
			} catch (e) {
				if (this.wanted === spaceId)
					this.error = e instanceof ApiError ? e : new ApiError([{ code: "LOAD_FAILED", message: String(e) }])
			} finally {
				if (this.wanted === spaceId) this.loading = false
			}
		},
	},
})
