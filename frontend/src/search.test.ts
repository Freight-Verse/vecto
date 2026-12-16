// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { effectScope, ref } from "vue"
import { matching, recordEntries, useRecordSearch, type SearchGroup } from "./search"

const item = (id: string, title: string, note: string | null = null, tone: string | null = null) => ({
	id,
	title,
	subtitle: "sub",
	note,
	tone,
})

describe("recordEntries", () => {
	it("links each record to its form and shows its note as the lists do", () => {
		const rows = recordEntries(
			[
				{ type: "load", items: [item("u1", "L-00042", "My Own Status", "orange")], total: 1 },
				{ type: "carrier", items: [item("c1", "Ridgeline", "review", "review")], total: 1 },
				{ type: "customer", items: [item("s1", "Acme", "3 open loads")], total: 1 },
			],
			"x",
		)
		expect(rows.map((r) => [r.kind, r.label, r.note, r.tone, r.to])).toEqual([
			["Load", "L-00042", "My Own Status", "warning", { name: "load", params: { loadRef: "L-00042" } }],
			["Carrier", "Ridgeline", "Review", "warning", { name: "carrier", params: { carrierId: "c1" } }],
			["Customer", "Acme", "3 open loads", undefined, { name: "customer", params: { customerId: "s1" } }],
		])
	})

	it("ends a group with See All only when more records match", () => {
		const rows = recordEntries([{ type: "load", items: [item("u1", "L-1")], total: 23 }], "acme")
		expect(rows[1]).toMatchObject({
			label: "See all 23 loads",
			to: { name: "loads", query: { q: "acme", all: "1" } },
		})
	})
})

it("matching filters by label, whatever the case", () => {
	const entries = [
		{ key: "a", kind: "Action", label: "New Load" },
		{ key: "b", kind: "Page", label: "Loads" },
	]
	expect(matching(entries, " LOADS ").map((e) => e.key)).toEqual(["b"])
	expect(matching(entries, "")).toHaveLength(2)
})

describe("useRecordSearch", () => {
	type Call = { url: string; signal: AbortSignal; answer: (groups: SearchGroup[]) => void; fail: () => void }
	let calls: Call[]
	let scope: ReturnType<typeof effectScope>
	beforeEach(() => {
		vi.useFakeTimers()
		calls = []
		scope = effectScope()
		vi.stubGlobal("fetch", (url: string, init: RequestInit) => {
			return new Promise((resolve) => {
				const reply = (ok: boolean, message: unknown) =>
					resolve({ ok, status: ok ? 200 : 500, json: async () => ({ message }) })
				calls.push({
					url: decodeURIComponent(url),
					signal: init.signal as AbortSignal,
					answer: (groups) => reply(true, { query: "", groups }),
					fail: () => reply(false, null),
				})
			})
		})
	})
	afterEach(() => {
		scope.stop()
		vi.useRealTimers()
		vi.unstubAllGlobals()
	})
	const group = (id: string): SearchGroup[] => [{ type: "load", items: [item(id, id)], total: 1 }]
	const settle = () => vi.advanceTimersByTimeAsync(0)

	it("asks once, 200 ms after the last key, and not for one character", async () => {
		const text = ref("")
		const search = scope.run(() => useRecordSearch(text))!
		text.value = "a"
		expect(search.state.value).toBe("idle")
		text.value = "ac"
		await vi.advanceTimersByTimeAsync(150)
		text.value = "acm"
		expect(search.state.value).toBe("loading") // at once: Enter must know
		await vi.advanceTimersByTimeAsync(199)
		expect(calls).toHaveLength(0)
		await vi.advanceTimersByTimeAsync(1)
		expect(calls.map((c) => c.url.split("?")[1])).toEqual(["query=acm"])
		text.value = "acm " // the same search
		await vi.advanceTimersByTimeAsync(300)
		expect(calls).toHaveLength(1)
	})

	it("drops the old answer and aborts its request when the text changes", async () => {
		const text = ref("")
		const search = scope.run(() => useRecordSearch(text))!
		text.value = "one"
		await vi.advanceTimersByTimeAsync(200)
		text.value = "two"
		expect(calls[0].signal.aborted).toBe(true)
		await vi.advanceTimersByTimeAsync(200)
		calls[1].answer(group("two"))
		await settle()
		calls[0].answer(group("one")) // late
		await settle()
		expect(search.groups.value[0].items[0].id).toBe("two")
		text.value = "three"
		expect(search.groups.value).toEqual([])
	})

	it("reports an error and tries again at once", async () => {
		const text = ref("")
		const search = scope.run(() => useRecordSearch(text))!
		text.value = "one"
		await vi.advanceTimersByTimeAsync(200)
		calls[0].fail()
		await settle()
		expect(search.state.value).toBe("error")
		search.retry()
		await settle()
		calls[1].answer(group("one"))
		await settle()
		expect([search.state.value, search.error.value]).toEqual(["ready", null])
	})
})
