import { describe, expect, it } from "vitest"
import { isStale, ownBuild } from "./build"

describe("build", () => {
	it("reads this page's build from its entry script", () => {
		const page = (...srcs: string[]) =>
			({ querySelectorAll: () => srcs.map((src) => ({ getAttribute: () => src })) }) as unknown as Document
		expect(
			ownBuild(
				page(
					"/assets/vecto/frontend/assets/frappe-ui-AbC.js",
					"/assets/vecto/frontend/assets/index-Cc7VAe_oB.js",
				),
			),
		).toBe("Cc7VAe_oB")
		expect(ownBuild(page("/src/main.ts"))).toBeNull() // yarn dev: no hashed entry
	})

	it("is stale only when both builds are known and differ", () => {
		expect(isStale("a", "b")).toBe(true)
		expect(isStale("a", "a")).toBe(false)
		expect(isStale(null, "b")).toBe(false)
		expect(isStale("a", null)).toBe(false)
	})
})
