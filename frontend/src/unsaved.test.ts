import { describe, expect, it } from "vitest"
import { effectScope, nextTick, ref } from "vue"
import { unsavedSummary, useUnsaved } from "./unsaved"

describe("unsaved", () => {
	it("lists what each screen holds, and forgets a screen when it goes", async () => {
		const count = ref(2)
		const scope = effectScope()
		scope.run(() => useUnsaved(() => ({ label: "Load L-00042", count: count.value })))
		expect(unsavedSummary()).toBe("Load L-00042 has 2 unsaved fields")
		count.value = 1
		await nextTick()
		expect(unsavedSummary()).toBe("Load L-00042 has 1 unsaved field")
		count.value = 0
		await nextTick()
		expect(unsavedSummary()).toBeNull()
		count.value = 3
		await nextTick()
		scope.stop()
		expect(unsavedSummary()).toBeNull()
	})
})
