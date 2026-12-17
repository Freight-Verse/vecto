import { afterEach, describe, expect, it } from "vitest"
import { __, setTranslations } from "./translate"

describe("__", () => {
	afterEach(() => setTranslations({}))

	it("falls back to the text and fills placeholders", () => {
		expect(__("Open Load")).toBe("Open Load")
		expect(__("{0} Selected", [3])).toBe("3 Selected")
	})

	it("uses translations, including renames in the same language, and context", () => {
		setTranslations({ "Open Load": "View Load", "{0} Selected": "{0} sélectionnés", "Status:Filter": "État" })
		expect(__("Open Load")).toBe("View Load")
		expect(__("{0} Selected", [2])).toBe("2 sélectionnés")
		expect(__("Status", null, "Filter")).toBe("État")
		expect(__("Status")).toBe("Status")
	})
})
