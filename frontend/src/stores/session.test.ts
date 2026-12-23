// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from "vitest"
import { createPinia, setActivePinia } from "pinia"

const get = vi.fn()
vi.mock("@/api", async (orig) => ({
	...(await orig<typeof import("@/api")>()),
	get: (...a: unknown[]) => get(...a),
}))

import { useSession } from "./session"

const row = (name: string, category: string, sequence: number, color = "Blue") => ({
	name,
	color,
	category,
	sequence,
	is_active: 1 as const,
})

describe("session statuses", () => {
	beforeEach(() => {
		setActivePinia(createPinia())
		get.mockReset()
	})

	it("refreshStatuses reads the Load Status list again, so a renamed status is used at once", async () => {
		const session = useSession()
		session.statuses = [row("Covering", "Tendering", 4, "Cyan")]
		get.mockResolvedValueOnce([row("Sourcing", "Tendering", 4, "Purple"), row("Tendered", "Tendering", 5)])

		await session.refreshStatuses()

		expect(get).toHaveBeenCalledWith(
			"frappe.client.get_list",
			expect.objectContaining({ doctype: "Load Status" }),
		)
		expect(session.statusesIn("Tendering")).toEqual(["Sourcing", "Tendered"])
		expect(session.statusColor("Sourcing")).toBe("purple")
		expect(session.statuses.some((s) => s.name === "Covering")).toBe(false)
	})

	it("refreshStatuses leaves the signed-in user alone", async () => {
		const session = useSession()
		session.boot = { user: "a@example.com", full_name: "A", roles: [] } as unknown as typeof session.boot
		get.mockResolvedValueOnce([])

		await session.refreshStatuses()

		expect(get).toHaveBeenCalledTimes(1)
		expect(session.boot?.user).toBe("a@example.com")
	})
})
