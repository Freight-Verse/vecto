// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { createMemoryHistory, createRouter } from "vue-router"
import { defineComponent, h } from "vue"
import SearchPalette from "./SearchPalette.vue"
import AppShell from "@/layouts/AppShell.vue"
import { useLayout } from "@/stores/layout"
import { useSession } from "@/stores/session"
import { useSpace } from "@/stores/space"

// Frappe UI's own command palette runs here; only the parts the shell takes from its main entry are stand-ins.
vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h: hh } = await import("vue")
	return {
		Tooltip: dc({
			setup:
				(_p, { slots }) =>
				() =>
					slots.default?.(),
		}),
		Dialog: dc({ setup: () => () => null }),
		Button: dc({ props: { label: String }, setup: (props) => () => hh("button", props.label) }),
	}
})
enableAutoUnmount(afterEach)

let answers: Record<string, unknown>
let pending: (() => void)[]
let hold = false

beforeEach(() => {
	setActivePinia(createPinia())
	answers = {}
	pending = []
	hold = false
	vi.stubGlobal("fetch", (url: string) => {
		const query = new URL(url, "http://x").searchParams.get("query") ?? ""
		const reply = () => {
			const found = answers[query]
			if (found === "error") return { ok: false, status: 500, json: async () => ({}) }
			const message = url.includes("search.everything") ? { query, groups: found ?? [] } : 0
			return { ok: true, status: 200, json: async () => ({ message }) }
		}
		if (!hold || !url.includes("search.everything")) return Promise.resolve(reply())
		return new Promise((resolve) => pending.push(() => resolve(reply())))
	})
	useSession().boot = {
		user: "d@example.com",
		roles: [],
		can_create_load: true,
		can_create_customer: true,
		can_create_carrier: false,
	} as never
	const page = (id: string) => ({ id, slug: id, title: id, legacy_path: `/${id}`, blocks: [] })
	useSpace().space = {
		id: "vecto",
		pages: [page("loads"), page("customers"), page("carriers")],
		navigation: [
			{ section: "Operations", items: [{ id: "n", label: "Loads", icon: "loads", page: "loads" }] },
		],
	} as never
})

async function makeRouter(path = "/loads") {
	const component = defineComponent({ render: () => h("div") })
	const router = createRouter({
		history: createMemoryHistory(),
		routes: [
			{ path: "/loads", name: "loads", component },
			{ path: "/customers", name: "customers", component },
			{ path: "/carriers", name: "carriers", component },
			{ path: "/loads/:loadRef", name: "load", component },
			{ path: "/carriers/:carrierId", name: "carrier", component },
			{ path: "/customers/:customerId", name: "customer", component },
		],
	})
	await router.push(path)
	return router
}

async function palette(path?: string) {
	const router = await makeRouter(path)
	const w = mount(SearchPalette, {
		props: { open: true, "onUpdate:open": (open: boolean) => w.setProps({ open }) },
		global: { plugins: [router] },
		attachTo: document.body,
	})
	await frame() // the dialog moves the focus in on the next frame
	return { w, router }
}
const $ = (selector: string) => document.querySelector(selector) as HTMLElement | null
const rows = () => [...document.querySelectorAll('[role="option"]')] as HTMLElement[]
const labels = () =>
	rows().map((r) => r.querySelector('[data-slot="command-palette-item-label"] > span')?.textContent?.trim())
const active = () => labels()[rows().findIndex((r) => r.dataset.state === "active")]
const status = () => $('.vecto-search [role="status"]')?.textContent?.trim()
const frame = async () => {
	await flushPromises()
	await new Promise((resolve) => requestAnimationFrame(resolve))
}
const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

async function type(text: string, wait = 230) {
	const input = $(".vecto-search input") as HTMLInputElement
	input.value = text
	input.dispatchEvent(new Event("input", { bubbles: true }))
	await flushPromises()
	if (wait) await sleep(wait)
	await flushPromises()
}
async function press(key: string) {
	$(".vecto-search input")!.dispatchEvent(
		new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }),
	)
	await flushPromises()
}
const load = (title: string) => ({ id: title, title, subtitle: "A → B", note: "Draft", tone: "gray" })
const loads = (total: number, ...titles: string[]) => [{ type: "load", items: titles.map(load), total }]

describe("SearchPalette", () => {
	it("starts with the actions the user may use, then the Space's pages", async () => {
		await palette()
		expect(labels()).toEqual([
			"New Load",
			"New Customer", // no New Carrier: not allowed
			"Ask Vecto AI Assistant",
			"Switch Theme",
			"Keyboard Shortcuts",
			"Loads",
		])
		useLayout().$patch({ lockedPaths: ["chat.open"] })
		await flushPromises()
		expect(labels()).not.toContain("Ask Vecto AI Assistant")
	})

	it("puts records above actions, makes the first active and opens it with Enter", async () => {
		const { w, router } = await palette()
		answers.load = loads(9, "L-1", "L-2")
		await type("load")
		expect(labels()).toEqual(["L-1", "L-2", "See all 9 loads", "New Load", "Loads"])
		expect([active(), status()]).toEqual(["L-1", "11 results"])
		await press("ArrowDown")
		expect(active()).toBe("L-2")
		await press("Enter")
		expect(router.currentRoute.value.path).toBe("/loads/L-2")
		expect(w.props("open")).toBe(false)
	})

	it("Enter waits for the answer to the current text", async () => {
		const { router } = await palette()
		answers.load = loads(1, "L-7")
		hold = true
		await type("load", 0)
		await press("Enter") // "New Load" is active, but the records aren't in
		expect(router.currentRoute.value.fullPath).toBe("/loads")
		await sleep(230)
		pending.forEach((answer) => answer())
		await flushPromises()
		await flushPromises()
		expect(router.currentRoute.value.path).toBe("/loads/L-7")
	})

	it("a row the user moved to opens at once, also while searching", async () => {
		const { router } = await palette()
		hold = true
		await type("load", 0)
		await press("ArrowDown")
		expect(active()).toBe("Loads")
		await press("ArrowUp")
		await press("Enter")
		expect(router.currentRoute.value.fullPath).toBe("/loads?new=1")
	})

	it("New Load keeps the search of the list behind it", async () => {
		const { router } = await palette("/loads?q=acme")
		await press("Enter")
		expect(router.currentRoute.value.query).toEqual({ q: "acme", new: "1" })
	})

	it("says when nothing matches", async () => {
		await palette()
		await type("xyz")
		expect([rows().length, status()]).toEqual([0, "No matches for “xyz”."])
	})

	it("keeps actions usable after an error, and retries", async () => {
		await palette()
		answers.load = "error"
		await type("load")
		expect(status()).toContain("Couldn't search records.")
		expect(labels()).toEqual(["New Load", "Loads"])
		answers.load = loads(1, "L-1")
		const retry = [...document.querySelectorAll("button")].find((b) => b.textContent === "Retry")!
		retry.click()
		await sleep(10)
		await flushPromises()
		expect([labels()[0], active()]).toEqual(["L-1", "L-1"])
	})

	it("emits the actions the shell carries out", async () => {
		const { w } = await palette()
		await type("theme")
		await press("Enter")
		expect(w.emitted("theme")).toHaveLength(1)
	})
})

describe("⌘K in the shell", () => {
	const key = async () => {
		window.dispatchEvent(new KeyboardEvent("keydown", { key: "k", metaKey: true }))
		await flushPromises()
	}
	async function shell() {
		const router = await makeRouter()
		mount(AppShell, {
			global: { plugins: [router] },
			slots: { default: '<input id="here" />' },
			attachTo: document.body,
		})
		await flushPromises()
	}

	it("opens from a field, closes again and returns the focus", async () => {
		await shell()
		$("#here")!.focus()
		await key()
		await sleep(10)
		expect(document.activeElement).toBe($(".vecto-search input"))
		await key()
		await sleep(10)
		expect($(".vecto-search")).toBeNull()
		expect(document.activeElement).toBe($("#here"))
	})

	it("doesn't open over a dialog", async () => {
		await shell()
		const dialog = document.createElement("div")
		dialog.setAttribute("role", "dialog")
		document.body.append(dialog)
		await key()
		expect($(".vecto-search")).toBeNull()
		dialog.remove()
		await key()
		await sleep(10)
		expect($(".vecto-search")).not.toBeNull()
	})
})
