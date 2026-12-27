// @vitest-environment happy-dom
import { afterEach, beforeEach, expect, it, vi } from "vitest"
import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { RouterView, createMemoryHistory, createRouter } from "vue-router"
import { defineComponent, h } from "vue"
import { useRecordList } from "./useRecordList"

vi.mock("frappe-ui", () => ({}))
enableAutoUnmount(afterEach)

const SAVED = [{ field: "city", op: "Is", value: "Dallas" }]
let searches: Record<string, string>[]
let saves: { filters: unknown }[]
const onNew = vi.fn()

beforeEach(() => {
	setActivePinia(createPinia())
	searches = []
	saves = []
	onNew.mockClear()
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
		return reply({ items: [], total: 0, next_cursor: null, has_more: false })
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
