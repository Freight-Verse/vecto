// @vitest-environment happy-dom
import { describe, expect, it } from "vitest"
import router from "@/router"

describe("load routes", () => {
	it("open a Load Form tab from the URL; Details has no suffix", () => {
		expect(router.resolve("/loads/L-00042/billing").params).toEqual({ loadRef: "L-00042", tab: "billing" })
		expect(router.resolve("/loads/L-00042/tender").name).toBe("load")
		expect(router.resolve("/loads/L-00042").params).toMatchObject({ loadRef: "L-00042" })
		expect(router.resolve({ name: "load", params: { loadRef: "L-00042", tab: "billing" } }).href).toBe(
			"/vecto/loads/L-00042/billing",
		)
	})
})
