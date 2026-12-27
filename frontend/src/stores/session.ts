import { defineStore } from "pinia"
import type { Boot } from "@/env"
import { get } from "@/api"

export type StatusRow = {
	name: string
	color: string | null
	category: string
	sequence: number
	is_active: 0 | 1
}

// Who is signed in, plus the Load Status list (names, colours, order) that badges and Kanban use. Boot data comes
// from the www page; the status list is read at start-up and again whenever statuses change (refreshStatuses).
let statusReads = 0

export const useSession = defineStore("session", {
	state: () => ({ boot: (window.vecto_boot || null) as Boot | null, statuses: [] as StatusRow[] }),
	getters: {
		statusColor: (state) => (status: string) =>
			(state.statuses.find((s) => s.name === status)?.color || "Gray").toLowerCase(),
		statusesIn: (state) => (category: string) =>
			state.statuses.filter((s) => s.category === category).map((s) => s.name),
	},
	actions: {
		async load() {
			if (!this.boot) {
				// `yarn dev` has no server-rendered boot data.
				const user = await get<string>("frappe.auth.get_logged_user")
				this.boot = { user, full_name: user, roles: [] } as unknown as Boot
			}
			await this.refreshStatuses()
		},
		/** Reads the Load Status list again: after a status is saved, added or reordered, or another admin changed one. */
		async refreshStatuses() {
			const mine = ++statusReads // only the latest read's answer is kept: an older one could undo a new status
			const statuses = await get<StatusRow[]>("frappe.client.get_list", {
				doctype: "Load Status",
				fields: ["name", "color", "category", "sequence", "is_active"],
				order_by: "sequence asc",
				limit_page_length: 0,
			})
			if (mine === statusReads) this.statuses = statuses
		},
	},
})
