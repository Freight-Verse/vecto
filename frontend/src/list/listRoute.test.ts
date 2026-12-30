// @vitest-environment happy-dom
import { afterEach, beforeEach, expect, it, vi } from "vitest"
import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { RouterView, createMemoryHistory, createRouter } from "vue-router"
import { defineComponent, h } from "vue"
import { useRecordList } from "./useRecordList"

vi.mock("frappe-ui", () => ({}))
vi.mock("./csv", async (original) => ({
	...(await original()),
	downloadCsv: vi.fn(),
	toCsv: vi.fn(() => ""),
}))
enableAutoUnmount(afterEach)

const SAVED = [{ field: "city", op: "Is", value: "Dallas" }]
let searches: Record<string, string>[]
// What a search answers: rows, or an HTTP failure.
let answer: {
	items?: { name: string; amount?: number }[]
	fail?: boolean
	wait?: Promise<void>
	next?: string
}
let saves: { filters: unknown }[]
const onNew = vi.fn()

beforeEach(() => {
	setActivePinia(createPinia())
	searches = []
	saves = []
	onNew.mockClear()
	answer = {}
	apiRef.current = undefined
	vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }))
	vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
		const reply = (message: unknown) => ({ ok: true, status: 200, json: async () => ({ message }) })
		if (url.includes("layout.get"))
			return reply({ layout: { version: 1, filters: SAVED }, locked_paths: [], source: null })
		if (url.includes("layout.save")) {
			saves.push(JSON.parse(String(init.body)).layout)
			return reply({})
		}
		searches.push(Object.fromEntries(new URL(url, "http://x").searchParams))
		const { items = [], fail, wait, next } = answer
		if (wait) await wait
		if (fail) return { ok: false, status: 500, json: async () => ({ exc_type: "Boom" }) }
		return reply({ items, total: items.length, next_cursor: next ?? null, has_more: !!next })
	})
})
afterEach(() => vi.useRealTimers())

const apiRef: { current?: ReturnType<typeof useRecordList<{ name: string }>> } = {}

async function list(path: string) {
	let api!: ReturnType<typeof useRecordList<{ name: string }>>
	const List = defineComponent({
		setup() {
			api = useRecordList<{ name: string }>({
				doctype: "Carrier",
				title: () => "",
				page: "carrier-list",
				method: "x.search",
				columns: [],
				pinned: [],
				hidden: [],
				filterFields: [{ key: "city", label: "City", type: "text" } as never],
				groups: [],
				searchArgs: (conditions) => (conditions.length ? { city: "Dallas" } : {}),
				csvName: "x",
				onNew,
			})
			apiRef.current = api
			return () => h("div")
		},
	})
	const router = createRouter({
		history: createMemoryHistory(),
		routes: [
			{ path: "/list", component: List },
			{ path: "/other", component: { render: () => null } },
		],
	})
	await router.push(path)
	mount(RouterView, { global: { plugins: [router] } })
	await flushPromises()
	return { api, router }
}

it("an ordinary search link keeps the saved filters; See All sets them aside", async () => {
	await list("/list?q=acme")
	expect(searches).toEqual([{ query: "acme", city: "Dallas", limit: "30" }])
	searches = []
	await list("/list?q=acme&all=1")
	expect(searches).toEqual([{ query: "acme", limit: "30" }])
})

it("See All works on the list that is open, and never saves over the filters", async () => {
	const { api, router } = await list("/list")
	searches = []
	for (const q of ["acme", "ridge"]) {
		await router.push(`/list?q=${q}&all=1`)
		await flushPromises()
	}
	expect(searches).toEqual([
		{ query: "acme", limit: "30" },
		{ query: "ridge", limit: "30" },
	])
	expect([api.query.value, api.layout.state.value.filters]).toEqual(["ridge", []])
	api.onSort("name", false) // something that does save
	await new Promise((resolve) => setTimeout(resolve, 1200))
	expect(saves.length).toBeGreaterThan(0)
	for (const saved of saves) expect(saved.filters).toEqual(SAVED)
})

it("?new=1 opens the New dialog once and leaves the address clean", async () => {
	const { router } = await list("/list?q=acme&new=1")
	expect(onNew).toHaveBeenCalledTimes(1)
	expect(router.currentRoute.value.fullPath).toBe("/list?q=acme")
	await router.push("/list?q=acme&new=1")
	await flushPromises()
	expect(onNew).toHaveBeenCalledTimes(2)
})

it("?new=1 waits for the first answer, which says whether the user may create", async () => {
	// The pages read can_create from that answer, in a value set up after the list: asking during setup crashed them.
	let answered: unknown = "not called"
	onNew.mockImplementation(() => (answered = apiRef.current?.last.value))
	const { api } = await list("/list?new=1")
	expect(onNew).toHaveBeenCalledTimes(1)
	expect(answered).toBe(api.last.value)
	expect(answered).toBeTruthy()
	onNew.mockReset()
})

it("ignores what the next page is asked while leaving", async () => {
	const { router } = await list("/list")
	searches = []
	await router.push("/other?q=acme&all=1&new=1")
	await flushPromises()
	expect([searches.length, onNew.mock.calls.length]).toEqual([0, 0])
	expect(router.currentRoute.value.fullPath).toBe("/other?q=acme&all=1&new=1")
})

it("a search keeps the page's own parameters, such as its view", async () => {
	const { api, router } = await list("/list?view=all&q=x&all=1")
	api.query.value = "acme"
	api.reload()
	await flushPromises()
	expect(router.currentRoute.value.query).toEqual({ view: "all", q: "acme" })
	api.query.value = ""
	api.reload()
	await flushPromises()
	expect(router.currentRoute.value.query).toEqual({ view: "all" })
})

it("Export Selected writes picked rows as the latest read shows them", async () => {
	const { toCsv } = await import("./csv")
	answer = { items: [{ name: "FB-1", amount: 500 }] }
	const { api } = await list("/list")
	api.toggle(api.rows.value[0])
	answer = { items: [{ name: "FB-1", amount: 450 }] } // someone corrected it
	await api.fetchPage(0, true)
	api.exportSelected()
	expect(vi.mocked(toCsv).mock.calls.at(-1)?.[1]).toEqual([{ name: "FB-1", amount: 450 }])
})

it("a quiet read that works clears the last failure", async () => {
	answer = { fail: true }
	const { api } = await list("/list")
	expect(api.error.value).toBeTruthy()
	answer = { items: [{ name: "C-1" }] }
	await api.fetchPage(0, true)
	expect(api.error.value).toBeNull()
})

it("a quiet read that replaced a foreground one still ends its loading", async () => {
	const { api } = await list("/list")
	let release!: () => void
	answer = { wait: new Promise<void>((resolve) => (release = resolve)) }
	const foreground = api.fetchPage(0)
	expect(api.loading.value).toBe(true)
	answer = {}
	await api.fetchPage(0, true) // the selection bar's Refresh
	release()
	await foreground
	expect(api.loading.value).toBe(false)
})

it("shownSearch is what the rows on screen were read with", async () => {
	const { api } = await list("/list?q=acme")
	expect(api.shownSearch.value).toEqual({ query: "acme", city: "Dallas", sort: undefined })
	api.query.value = "ridge" // typed, not read yet
	expect(api.shownSearch.value?.query).toBe("acme")
	await api.fetchPage(0) // paging or a refresh reads what is typed
	expect(api.shownSearch.value?.query).toBe("ridge")
	answer = { fail: true }
	api.query.value = "zzz"
	await api.fetchPage(0)
	expect(api.shownSearch.value?.query).toBe("ridge") // a failed read leaves the rows, and what they were read with
})

it("a reset that fails can be retried from the first page", async () => {
	const { api } = await list("/list")
	answer = { items: [{ name: "a" }] }
	api.page.value = 2 // as if on page three
	answer = { fail: true }
	api.reload()
	await flushPromises()
	expect(api.page.value).toBe(0)
	answer = { items: [{ name: "b" }] }
	searches = []
	await api.fetchPage(api.page.value) // Retry
	expect(searches).toHaveLength(1)
})

it("a cursor isn't sent with a different search: it starts from page one", async () => {
	answer = { items: [{ name: "a" }], next: "acme-page-2" }
	const { api } = await list("/list?q=acme")
	answer = { items: [{ name: "b" }] }
	api.query.value = "ridge" // typed, then Next without Enter
	searches = []
	await api.fetchPage(1)
	expect(searches[0].cursor).toBeUndefined()
	expect(api.page.value).toBe(0)
})

it("a different search that fails can be retried", async () => {
	answer = { items: [{ name: "a" }], next: "acme-page-2" }
	const { api } = await list("/list?q=acme")
	await api.fetchPage(1) // on page two
	expect(api.page.value).toBe(1)
	answer = { fail: true }
	api.query.value = "ridge" // typed, then Next without Enter
	await api.fetchPage(1)
	expect(api.page.value).toBe(0)
	answer = { items: [{ name: "b" }] }
	searches = []
	await api.fetchPage(api.page.value) // Retry
	expect(searches).toHaveLength(1)
})
