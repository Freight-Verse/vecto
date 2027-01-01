// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { createMemoryHistory, createRouter } from "vue-router"
import { defineComponent, h } from "vue"
import type { ChatStatus, Conversation, ConversationRow } from "@/chat"
import { chatGroups, toolsUsed } from "@/chat"

// Frappe UI's source doesn't load under Vitest: stand-ins that keep the labels, inputs and menu items.
vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const passthrough = dc({
		setup:
			(_p, { slots }) =>
			() =>
				h("div", slots.default?.()),
	})
	return {
		Button: dc({
			inheritAttrs: false,
			props: { label: String, disabled: Boolean, loading: Boolean },
			setup:
				(p, { attrs }) =>
				() =>
					h("button", { ...attrs, disabled: p.disabled || p.loading }, p.label),
		}),
		TextInput: dc({
			inheritAttrs: false,
			props: { modelValue: String, placeholder: String },
			emits: ["update:modelValue"],
			setup:
				(p, { attrs, emit }) =>
				() =>
					h("input", {
						...attrs,
						value: p.modelValue ?? "",
						placeholder: p.placeholder,
						onInput: (e: Event) => emit("update:modelValue", (e.target as HTMLInputElement).value),
					}),
		}),
		Textarea: dc({
			inheritAttrs: false,
			props: { modelValue: String, disabled: Boolean },
			emits: ["update:modelValue"],
			setup:
				(p, { attrs, emit }) =>
				() =>
					h("textarea", {
						...attrs,
						value: p.modelValue ?? "",
						disabled: p.disabled,
						onInput: (e: Event) => emit("update:modelValue", (e.target as HTMLTextAreaElement).value),
					}),
		}),
		// The menu's items render as buttons, so a test can pick Rename or Delete.
		Dropdown: dc({
			props: { options: Array },
			setup:
				(p, { slots }) =>
				() =>
					h("div", [
						slots.default?.(),
						...((p.options ?? []) as { label: string; onClick: () => void }[]).map((o) =>
							h("button", { "data-menu": o.label, onClick: o.onClick }, o.label),
						),
					]),
		}),
		Tooltip: passthrough,
		toast: { success: vi.fn(), error: vi.fn() },
	}
})
const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock("@/api", async (importOriginal) => ({ ...(await importOriginal<object>()), ...api }))
vi.mock("@/realtime/socket", async () => {
	const { ref } = await import("vue")
	return { status: ref("live"), onEvent: () => () => {}, onConnect: () => () => {} }
})
// The shared preview dialog has its own tests: here it shows what it would send, and Confirm reports done.
vi.mock("@/components/loads/WritePreviewDialog.vue", async () => {
	const { defineComponent: dc, h } = await import("vue")
	return {
		default: dc({
			props: {
				open: Boolean,
				method: String,
				args: Object,
				title: String,
				confirmLabel: String,
				show: Function,
				pin: Function,
			},
			emits: ["done", "update:open"],
			setup:
				(p, { emit, slots }) =>
				() =>
					p.open
						? h("div", { "data-dialog": p.method, "data-args": JSON.stringify(p.args) }, [
								h("h2", p.title),
								// What the preview's Now and After Confirm columns would show for a title change.
								// What Confirm sends on top of the args captured at Preview.
								h("p", { "data-pinned": JSON.stringify((p.pin as (() => object) | undefined)?.() ?? {}) }),
								h("p", { "data-preview": "" }, [
									(p.show as (f: string, v: unknown, s: string) => string)("title", null, "from"),
									" → ",
									(p.show as (f: string, v: unknown, s: string) => string)("title", null, "to"),
								]),
								slots.default?.(),
								h(
									"button",
									{
										"data-confirm": "",
										onClick: () => {
											emit("update:open", false)
											emit("done", { ok: true })
										},
									},
									p.confirmLabel,
								),
							])
						: null,
		}),
	}
})

import VectoAi from "@/pages/VectoAi.vue"
import { useChat } from "@/stores/chat"
import { useSession } from "@/stores/session"
import { recordTitle } from "@/recordTitle"

const READY: ChatStatus = {
	ready: true,
	reason: null,
	models: [{ name: "m1", title: "Model One", provider: "anthropic" }],
	default: "m1",
	can_manage: false,
	max_tool_calls: 10,
	max_tokens: 8000,
	tokens_today: 0,
}
const today = `${new Intl.DateTimeFormat("en-CA").format(new Date())} 09:00:00`
const ROWS: ConversationRow[] = [
	{ name: "c1", title: "Uncovered pickups this week", last_message_at: today, model: "m1" },
	{ name: "c2", title: "Exceptions and rates", last_message_at: "2026-01-02 10:00:00", model: "m1" },
]
const CHAT: Conversation = {
	name: "c1",
	title: "Uncovered pickups this week",
	model: "m1",
	page_context: { route: "loads", label: "Loads", doctype: "Load Order" },
	messages: [
		{
			name: "u1",
			role: "user",
			content: "Which pickups are uncovered?",
			status: "done",
			model: "m1",
			error_code: null,
			parts: [],
		},
		{
			name: "a1",
			role: "assistant",
			content: "Two loads.",
			status: "done",
			model: "m1",
			error_code: null,
			parts: [
				{ type: "step", tool: "vecto_load_search", ok: true, code: null },
				{ type: "text", text: "Two loads." },
				{ type: "step", tool: "vecto_load_search", ok: true, code: null },
			],
		},
	] as never,
}

function makeRouter() {
	const page = defineComponent({ render: () => h("div") })
	return createRouter({
		history: createMemoryHistory(),
		routes: [
			{ path: "/ai", name: "ai", component: page },
			{ path: "/s/:spaceId/p/:pageSlug", name: "space-page", component: page },
			{ path: "/settings/vecto", component: page },
			{ path: "/ai-audit-log", name: "ai-audit-log", component: page },
		],
	})
}

async function mountPage(rows = ROWS, status = READY) {
	api.get.mockImplementation(async (method: string, args: Record<string, unknown> = {}) => {
		if (method === "vecto.api.chat.status") return status
		if (method === "vecto.api.chat.conversations") {
			const q = String(args.query ?? "").toLowerCase()
			const items = rows.filter((r) => r.title.toLowerCase().includes(q))
			return { items, next_cursor: null, has_more: false }
		}
		if (method === "vecto.api.chat.conversation") {
			// A fresh copy per read, as the server sends, of the chat asked for.
			const row = rows.find((r) => r.name === args.name)
			return { ...structuredClone(CHAT), ...(row ? { name: row.name, title: row.title } : {}) }
		}
		throw new Error(`unexpected ${method}`)
	})
	const router = makeRouter()
	await router.push("/ai")
	document.body.innerHTML = '<div id="page-actions"></div>'
	const w = mount(VectoAi, { global: { plugins: [router] }, attachTo: document.body })
	await flushPromises()
	return { w, router }
}
const chatsList = (w: ReturnType<typeof mount>) =>
	w.findAll('[data-part="vecto.ai.chat"]').map((r) => r.find("button").text())

beforeEach(() => {
	setActivePinia(createPinia())
	api.get.mockReset()
	api.post.mockReset()
	useSession().boot = { full_name: "Anupam Kumar" } as never
	vi.useRealTimers()
})

describe("chat helpers", () => {
	it("groups chats by day: Today, Yesterday, Earlier", () => {
		const now = new Date("2026-12-31T12:00:00Z")
		const rows = [
			{ name: "a", title: "A", last_message_at: "2026-12-31 09:00:00", model: null },
			{ name: "b", title: "B", last_message_at: "2026-12-30 09:00:00", model: null },
			{ name: "c", title: "C", last_message_at: "2026-12-01 09:00:00", model: null },
			{ name: "d", title: "D", last_message_at: null, model: null },
		]
		expect(chatGroups(rows, now, "UTC").map((g) => [g.label, g.rows.map((r) => r.name)])).toEqual([
			["Today", ["a"]],
			["Yesterday", ["b"]],
			["Earlier", ["c", "d"]],
		])
	})

	it("lists each tool once, Confirm for one that proposed a change", () => {
		const messages = [
			{
				parts: [
					{ type: "step", tool: "vecto_load_search", ok: true, code: null },
					{ type: "step", tool: "vecto_load_tender", ok: true, code: null },
					{ type: "preview", tool: "vecto_load_tender" },
					{ type: "step", tool: "vecto_load_search", ok: true, code: null },
				],
			},
		] as never
		expect(toolsUsed(messages)).toEqual([
			{ tool: "vecto_load_search", use: "read" },
			{ tool: "vecto_load_tender", use: "confirm" },
		])
	})

	it("calls a tool whose every call was refused Failed, not Read (Codex)", () => {
		const messages = [
			{
				parts: [
					{ type: "step", tool: "vecto_load_tender", ok: false, code: "NOT_PERMITTED" },
					{ type: "step", tool: "vecto_load_search", ok: false, code: "INVALID_VALUE" },
					{ type: "step", tool: "vecto_load_search", ok: true, code: null },
				],
			},
		] as never
		expect(toolsUsed(messages)).toEqual([
			{ tool: "vecto_load_tender", use: "failed" },
			{ tool: "vecto_load_search", use: "read" },
		])
	})
})

describe("the Vecto AI page", () => {
	it("takes a Try in Chat question into its box, unsent, when the panel is locked closed", async () => {
		const { w } = await mountPage()
		useChat().tryInChat("Summarize the exceptions in Loads List.")
		await flushPromises()
		expect((w.find("textarea").element as HTMLTextAreaElement).value).toBe(
			"Summarize the exceptions in Loads List.",
		)
		expect(useChat().composerDraft).toBeNull()
		expect(api.post).not.toHaveBeenCalled()
		w.unmount()
	})

	it("hides the chips while another chat opens, and holds a Send chip at the daily limit (Codex)", async () => {
		let release: (v: unknown) => void = () => {}
		const chip = {
			name: "a1",
			label: "Late Loads",
			prompt: "Which loads are late?",
			kind: "Ask",
			send: "Send",
		}
		api.get.mockImplementation(async (method: string, args: Record<string, unknown> = {}) => {
			if (method === "vecto.api.chat.status") return READY
			if (method === "vecto.api.chat.conversations")
				return { items: ROWS, next_cursor: null, has_more: false }
			if (method === "vecto.api.ai_actions.for_page")
				return { actions: [chip], can_manage: false, load: null }
			if (method === "vecto.api.chat.conversation") {
				if (args.name === "c2") return new Promise((r) => (release = r))
				return structuredClone(CHAT)
			}
			throw new Error(`unexpected ${method}`)
		})
		const router = makeRouter()
		await router.push("/ai")
		document.body.innerHTML = '<div id="page-actions"></div>'
		const w = mount(VectoAi, { global: { plugins: [router] }, attachTo: document.body })
		await flushPromises()
		await w.findAll('[data-part="vecto.ai.chat"] button')[0].trigger("click")
		await flushPromises()
		const chips = () => w.find('[data-part="vecto.ai.actions"]')
		expect(chips().exists()).toBe(true)

		// The company's tokens are used up: the chip sends nothing, as the box's own Send wouldn't.
		const chat = useChat()
		chat.status = { ...READY, daily_limit: 100, company_tokens_today: 100 }
		await flushPromises()
		await chips().find("button").trigger("click")
		await flushPromises()
		expect(api.post).not.toHaveBeenCalled()
		chat.status = READY

		// Another chat is opening: the last one's actions aren't offered for it.
		await w.findAll('[data-part="vecto.ai.chat"]')[1].find("button").trigger("click")
		await flushPromises()
		expect(chips().exists()).toBe(false)
		release({ ...structuredClone(CHAT), name: "c2", title: "Exceptions and rates" })
		await flushPromises()
		expect(chips().exists()).toBe(true)
		w.unmount()
	})

	it("lists the person's chats by day and opens one with what it is working on and its tools", async () => {
		const { w } = await mountPage()
		const groups = w.findAll('[data-part="vecto.ai.chats"] h3').map((g) => g.text())
		expect(groups).toEqual(["Today", "Earlier"])
		expect(chatsList(w)).toEqual(["Uncovered pickups this week", "Exceptions and rates"])

		await w.findAll('[data-part="vecto.ai.chat"] button')[0].trigger("click")
		await flushPromises()
		expect(w.find('[data-part="vecto.chat.thread"]').text()).toContain("Which pickups are uncovered?")
		expect(w.find('[aria-current="page"]').text()).toBe("Uncovered pickups this week")
		expect(w.find('[data-part="vecto.ai.working_on.page"]').text()).toContain("Loads")
		const tools = w.find('[data-part="vecto.ai.working_on.tools"]')
		expect(tools.findAll("li").map((l) => l.text())).toEqual(["vecto_load_searchRead"])
		w.unmount()
	})

	it("keeps chats loaded with Show More when one is opened, renamed or deleted (Codex)", async () => {
		const many = Array.from({ length: 31 }, (_, i) => ({
			name: `c${i + 1}`,
			title: `Chat ${i + 1}`,
			last_message_at: "2026-01-02 10:00:00",
			model: "m1",
		}))
		api.get.mockImplementation(async (method: string, args: Record<string, unknown> = {}) => {
			if (method === "vecto.api.chat.status") return READY
			if (method === "vecto.api.chat.conversations")
				return args.cursor
					? { items: many.slice(30), next_cursor: null, has_more: false }
					: { items: many.slice(0, 30), next_cursor: "30", has_more: true }
			if (method === "vecto.api.chat.conversation") return { ...CHAT, name: "c31", title: "Chat 31" }
			throw new Error(`unexpected ${method}`)
		})
		const router = makeRouter()
		await router.push("/ai")
		const w = mount(VectoAi, { global: { plugins: [router] }, attachTo: document.body })
		await flushPromises()
		await w
			.findAll("button")
			.find((b) => b.text() === "Show More")!
			.trigger("click")
		await flushPromises()
		expect(chatsList(w)).toHaveLength(31)
		// The rail's reads (Recent, the welcome's three, reads again after a change on its own).
		const reads = () =>
			api.get.mock.calls.filter((c) => c[0] === "vecto.api.chat.conversations" && c[1]?.limit === 30).length
		const before = reads()
		await w.findAll('[data-part="vecto.ai.chat"]')[30].find("button").trigger("click")
		await flushPromises()
		expect(chatsList(w)).toHaveLength(31)
		expect(w.find('[aria-current="page"]').text()).toBe("Chat 31")
		await w.findAll('[data-menu="Rename"]')[30].trigger("click")
		await w.find('[data-dialog="vecto.api.chat.rename"] input').setValue("Renamed")
		await w.find("[data-confirm]").trigger("click")
		await flushPromises()
		expect(chatsList(w)).toHaveLength(31)
		await w.findAll('[data-menu="Delete"]')[0].trigger("click")
		await w.find("[data-confirm]").trigger("click")
		await flushPromises()
		expect(chatsList(w)).toHaveLength(30)
		expect(chatsList(w)).toContain("Renamed")
		expect(reads()).toBe(before)
		w.unmount()
	})

	it("moves the Show More cursor when a loaded chat is deleted, so none is skipped (Codex)", async () => {
		const many = Array.from({ length: 31 }, (_, i) => ({
			name: `c${i + 1}`,
			title: `Chat ${i + 1}`,
			last_message_at: "2026-01-02 10:00:00",
			model: "m1",
		}))
		api.get.mockImplementation(async (method: string, args: Record<string, unknown> = {}) => {
			if (method === "vecto.api.chat.status") return READY
			if (method === "vecto.api.chat.conversations")
				return args.cursor
					? { items: many.slice(Number(args.cursor)), next_cursor: null, has_more: false }
					: { items: many.slice(0, 30), next_cursor: "30", has_more: true }
			throw new Error(`unexpected ${method}`)
		})
		const router = makeRouter()
		await router.push("/ai")
		const w = mount(VectoAi, { global: { plugins: [router] }, attachTo: document.body })
		await flushPromises()
		await w.findAll('[data-menu="Delete"]')[0].trigger("click")
		await w.find("[data-confirm]").trigger("click")
		await flushPromises()
		many.shift() // deleted on the server too: the 31st chat is now at offset 29
		await w
			.findAll("button")
			.find((b) => b.text() === "Show More")!
			.trigger("click")
		await flushPromises()
		expect(api.get).toHaveBeenLastCalledWith(
			"vecto.api.chat.conversations",
			expect.objectContaining({ cursor: "29" }),
		)
		expect(chatsList(w)).toHaveLength(30)
		expect(chatsList(w)).toContain("Chat 31")
		w.unmount()
	})

	it("reads the search again after a rename, so a chat that no longer matches goes (Codex)", async () => {
		vi.useFakeTimers()
		const { w } = await mountPage()
		await w.find('input[type="search"]').setValue("pickups")
		await vi.advanceTimersByTimeAsync(300)
		await flushPromises()
		expect(chatsList(w)).toEqual(["Uncovered pickups this week"])
		ROWS[0].title = "Invoices" // what the server now has
		try {
			await w.find('[data-menu="Rename"]').trigger("click")
			await w.find('[data-dialog="vecto.api.chat.rename"] input').setValue("Invoices")
			await w.find("[data-confirm]").trigger("click")
			await flushPromises()
			expect(chatsList(w)).toEqual([])
		} finally {
			ROWS[0].title = "Uncovered pickups this week"
		}
		w.unmount()
	})

	it("shows the old and new titles in the rename preview, which the server leaves out (Codex)", async () => {
		const { w } = await mountPage()
		await w.find('[data-menu="Rename"]').trigger("click")
		await w.find('[data-dialog="vecto.api.chat.rename"] input').setValue("Pickups to cover")
		expect(w.find("[data-preview]").text()).toBe("Uncovered pickups this week → Pickups to cover")
		w.unmount()
	})

	it("moves the cursor when a new chat joins the list, so Show More repeats none (Codex)", async () => {
		const many = Array.from({ length: 31 }, (_, i) => ({
			name: `c${i + 1}`,
			title: `Chat ${i + 1}`,
			last_message_at: "2026-01-02 10:00:00",
			model: "m1",
		}))
		api.get.mockImplementation(async (method: string, args: Record<string, unknown> = {}) => {
			if (method === "vecto.api.chat.status") return READY
			if (method === "vecto.api.chat.conversations")
				return args.cursor
					? { items: many.slice(Number(args.cursor)), next_cursor: null, has_more: false }
					: { items: many.slice(0, 30), next_cursor: "30", has_more: true }
			throw new Error(`unexpected ${method}`)
		})
		const router = makeRouter()
		await router.push("/ai")
		const w = mount(VectoAi, { global: { plugins: [router] }, attachTo: document.body })
		await flushPromises()
		api.post.mockResolvedValue({ ok: true, conversation: "new1", message: "a1" })
		await w.find("textarea").setValue("Anything late?")
		await w.find("textarea").trigger("keydown", { key: "Enter" })
		await flushPromises()
		const chat = useChat()
		expect(chat.conversation?.name).toBe("new1")
		expect(chatsList(w)).toHaveLength(31)
		many.unshift({
			name: "new1",
			title: "Anything late?",
			last_message_at: "2026-12-31 09:00:00",
			model: "m1",
		})
		await w
			.findAll("button")
			.find((b) => b.text() === "Show More")!
			.trigger("click")
		await flushPromises()
		expect(api.get).toHaveBeenLastCalledWith(
			"vecto.api.chat.conversations",
			expect.objectContaining({ cursor: "31" }),
		)
		expect(chatsList(w)).toHaveLength(32)
		w.unmount()
	})

	it("drops a list read sent before a delete, so the deleted chat doesn't come back (Codex)", async () => {
		const { w } = await mountPage()
		let release: (v: unknown) => void = () => {}
		const stale = { items: [...ROWS], next_cursor: null, has_more: false }
		api.get.mockImplementationOnce(() => new Promise((res) => (release = res)))
		;(w.vm as unknown as { $: { setupState: { loadList: () => Promise<void> } } }).$.setupState.loadList()
		await w.findAll('[data-menu="Delete"]')[0].trigger("click")
		const deleted = ROWS.shift()! // the server deletes it before Confirm reports done
		try {
			await w.find("[data-confirm]").trigger("click")
			await flushPromises()
			release(stale) // the read sent before the delete, still listing the deleted chat
			await flushPromises()
			expect(chatsList(w)).toEqual(["Exceptions and rates"])
		} finally {
			ROWS.unshift(deleted)
		}
		w.unmount()
	})

	it("Confirm sends the title the rename preview shows, even if typed while it loaded (Codex)", async () => {
		const { w } = await mountPage()
		await w.find('[data-menu="Rename"]').trigger("click")
		await w.find('[data-dialog="vecto.api.chat.rename"] input').setValue("Pickups to cover")
		expect(JSON.parse(w.find("[data-pinned]").attributes("data-pinned")!)).toEqual({
			title: "Pickups to cover",
		})
		expect(w.find("[data-preview]").text()).toContain("→ Pickups to cover")
		w.unmount()
	})

	it("reads an active search again when a question starts a chat (Codex)", async () => {
		vi.useFakeTimers()
		const { w } = await mountPage()
		await w.find('input[type="search"]').setValue("late")
		await vi.advanceTimersByTimeAsync(300)
		await flushPromises()
		expect(chatsList(w)).toEqual([])
		ROWS.unshift({ name: "new1", title: "Anything late?", last_message_at: today, model: "m1" })
		try {
			api.post.mockResolvedValue({ ok: true, conversation: "new1", message: "a1" })
			await w.find("textarea").setValue("Anything late?")
			await w.find("textarea").trigger("keydown", { key: "Enter" })
			await flushPromises()
			expect(chatsList(w)).toEqual(["Anything late?"])
		} finally {
			ROWS.shift()
		}
		w.unmount()
	})

	it("names a new chat with the title the server saved, read from the owner's list (Codex)", async () => {
		const { w } = await mountPage()
		const long = "Which loads pick up today and still have no carrier, and which of those are reefer loads?"
		ROWS.unshift({ name: "new1", title: "Which loads pick up today…", last_message_at: today, model: "m1" })
		try {
			// The send's answer carries no title: it's kept for replays, which TMS Admins can read.
			api.post.mockResolvedValue({ ok: true, conversation: "new1", message: "a1" })
			await w.find("textarea").setValue(long)
			await w.find("textarea").trigger("keydown", { key: "Enter" })
			await flushPromises()
			expect(api.get).toHaveBeenCalledWith("vecto.api.chat.conversation", { name: "new1" })
			expect(chatsList(w)[0]).toBe("Which loads pick up today…")
			expect(useChat().conversation?.title).toBe("Which loads pick up today…")
		} finally {
			ROWS.shift()
		}
		w.unmount()
	})

	it("lists a chat whose first question finished sending after another chat was opened (Codex)", async () => {
		const { w } = await mountPage()
		let answer: (v: unknown) => void = () => {}
		api.post.mockImplementation(() => new Promise((res) => (answer = res)))
		await w.find("textarea").setValue("Anything late?")
		await w.find("textarea").trigger("keydown", { key: "Enter" })
		await flushPromises()
		await w.findAll('[data-part="vecto.ai.chat"] button')[0].trigger("click") // opens c1 meanwhile
		await flushPromises()
		ROWS.unshift({ name: "new1", title: "Anything late?", last_message_at: today, model: "m1" })
		try {
			answer({ ok: true, conversation: "new1", message: "a1" })
			await flushPromises()
			expect(useChat().conversation?.name).toBe("c1")
			expect(chatsList(w)[0]).toBe("Anything late?")
		} finally {
			ROWS.shift()
		}
		w.unmount()
	})

	it("Working On shows the page a new chat was asked on (Codex)", async () => {
		const { w } = await mountPage()
		// As the panel does on a load's page: the question goes with that page.
		api.post.mockResolvedValue({ ok: true, conversation: "new1", message: "a1" })
		await useChat().send("Where is it?", {
			route: "load",
			label: "L-00042",
			doctype: "Load Order",
			record: "L-00042",
		})
		await flushPromises()
		expect(w.find('[data-part="vecto.ai.working_on.page"]').text()).toContain("L-00042")
		w.unmount()
	})

	it("Working On follows a follow-up asked on another page (Codex)", async () => {
		const { w } = await mountPage()
		await useChat().open("c1")
		await flushPromises()
		api.post.mockResolvedValue({ ok: true, conversation: "c1", message: "a2" })
		await useChat().send("And this one?", {
			route: "load",
			label: "L-00077",
			doctype: "Load Order",
			record: "L-00077",
		})
		await flushPromises()
		expect(w.find('[data-part="vecto.ai.working_on.page"]').text()).toContain("L-00077")
		w.unmount()
	})

	it("doesn't carry a draft into another chat (Codex)", async () => {
		const { w } = await mountPage()
		await w.find("textarea").setValue("Half a question")
		await w.findAll('[data-part="vecto.ai.chat"]')[1].find("button").trigger("click")
		await flushPromises()
		expect((w.find("textarea").element as HTMLTextAreaElement).value).toBe("")
		w.unmount()
	})

	it("keeps a rename made while a new chat's title was being read (Codex)", async () => {
		const { w } = await mountPage()
		let titled: (v: unknown) => void = () => {}
		const before = { ...structuredClone(CHAT), name: "new1", title: "Anything late?" }
		const base = api.get.getMockImplementation()!
		api.get.mockImplementation((method: string, args: Record<string, unknown> = {}) =>
			method === "vecto.api.chat.conversation" && args.name === "new1"
				? new Promise((res) => (titled = res))
				: base(method, args),
		)
		api.post.mockResolvedValue({ ok: true, conversation: "new1", message: "a1" })
		await w.find("textarea").setValue("Anything late?")
		await w.find("textarea").trigger("keydown", { key: "Enter" })
		await flushPromises()
		await w.findAll('[data-menu="Rename"]')[0].trigger("click")
		await w.find('[data-dialog="vecto.api.chat.rename"] input').setValue("Late loads")
		await w.find("[data-confirm]").trigger("click")
		await flushPromises()
		titled(before) // read before the rename
		await flushPromises()
		expect(chatsList(w)[0]).toBe("Late loads")
		expect(useChat().conversation?.title).toBe("Late loads")
		w.unmount()
	})

	it("names a new chat by its ID even when another chat is newer by then (Codex)", async () => {
		const { w } = await mountPage()
		let answer: (v: unknown) => void = () => {}
		api.post.mockImplementation(() => new Promise((res) => (answer = res)))
		await w.find("textarea").setValue("Anything late?")
		await w.find("textarea").trigger("keydown", { key: "Enter" })
		await flushPromises()
		await w.findAll('[data-part="vecto.ai.chat"]')[1].find("button").trigger("click")
		await flushPromises()
		// Saved, and then another tab's chat became the newest.
		ROWS.unshift(
			{ name: "other", title: "From another tab", last_message_at: today, model: "m1" },
			{ name: "new1", title: "Anything late?", last_message_at: today, model: "m1" },
		)
		try {
			answer({ ok: true, conversation: "new1", message: "a1" })
			await flushPromises()
			expect(chatsList(w)[0]).toBe("Anything late?")
		} finally {
			ROWS.splice(0, 2)
		}
		w.unmount()
	})

	it("clears a draft when Recent on the welcome opens a chat, and when the open chat is deleted (Codex)", async () => {
		const { w } = await mountPage()
		await flushPromises()
		await w.find("textarea").setValue("Half a question")
		await w.find('[data-part="vecto.chat.welcome.recent"]').trigger("click")
		await flushPromises()
		expect((w.find("textarea").element as HTMLTextAreaElement).value).toBe("")
		await w.find("textarea").setValue("Another half")
		await w.find('[data-menu="Delete"]').trigger("click")
		await w.find("[data-confirm]").trigger("click")
		await flushPromises()
		expect(useChat().conversation).toBeNull()
		expect((w.find("textarea").element as HTMLTextAreaElement).value).toBe("")
		w.unmount()
	})

	it("doesn't reopen the open chat, so a question's retry is kept (Codex)", async () => {
		const { w } = await mountPage()
		await w.findAll('[data-part="vecto.ai.chat"]')[0].find("button").trigger("click")
		await flushPromises()
		const reads = () => api.get.mock.calls.filter((c) => c[0] === "vecto.api.chat.conversation").length
		const before = reads()
		await w.findAll('[data-part="vecto.ai.chat"]')[0].find("button").trigger("click")
		await flushPromises()
		expect(reads()).toBe(before)
		w.unmount()
	})

	it("clears a draft when going back to a chat a question was sent to before (Codex)", async () => {
		const { w } = await mountPage()
		await w.findAll('[data-part="vecto.ai.chat"]')[0].find("button").trigger("click")
		await flushPromises()
		api.post.mockResolvedValue({ ok: true, conversation: "c1", message: "a2" })
		await w.find("textarea").setValue("A follow-up")
		await w.find("textarea").trigger("keydown", { key: "Enter" })
		await flushPromises()
		const chat = useChat()
		chat.messages = chat.messages.map((m) => ({ ...m, status: "done" })) // the answer finished
		document.querySelector<HTMLButtonElement>('[data-part="vecto.ai.new"]')!.click()
		await flushPromises()
		await w.find("textarea").setValue("For a new chat")
		await w.findAll('[data-part="vecto.ai.chat"]')[0].find("button").trigger("click")
		await flushPromises()
		expect((w.find("textarea").element as HTMLTextAreaElement).value).toBe("")
		w.unmount()
	})

	it("opens the current chat again after a switch failed, to leave the error (Codex)", async () => {
		const { w } = await mountPage()
		await w.findAll('[data-part="vecto.ai.chat"]')[0].find("button").trigger("click")
		await flushPromises()
		const base = api.get.getMockImplementation()!
		api.get.mockImplementation((method: string, args: Record<string, unknown> = {}) =>
			method === "vecto.api.chat.conversation" && args.name === "c2"
				? Promise.reject(new Error("Failed to fetch"))
				: base(method, args),
		)
		await w.findAll('[data-part="vecto.ai.chat"]')[1].find("button").trigger("click")
		await flushPromises()
		expect(useChat().error).toBeTruthy()
		await w.findAll('[data-part="vecto.ai.chat"]')[0].find("button").trigger("click")
		await flushPromises()
		expect(useChat().error).toBeFalsy()
		expect(w.find('[data-part="vecto.chat.thread"]').exists()).toBe(true)
		w.unmount()
	})

	it("drops a Recent read sent before a delete, so the deleted chat stays gone (Codex)", async () => {
		const { w } = await mountPage()
		const chat = useChat()
		let late: (v: unknown) => void = () => {}
		const base = api.get.getMockImplementation()!
		api.get.mockImplementationOnce(() => new Promise((res) => (late = res)))
		void chat.loadRecent() // e.g. an answer that just finished
		api.get.mockImplementation(base)
		await w.findAll('[data-menu="Delete"]')[0].trigger("click")
		const deleted = ROWS.shift()!
		try {
			await w.find("[data-confirm]").trigger("click")
			await flushPromises()
			late({ items: [deleted, ...ROWS] }) // read before the delete
			await flushPromises()
			expect(chat.recent.map((r) => r.name)).not.toContain(deleted.name)
		} finally {
			ROWS.unshift(deleted)
		}
		w.unmount()
	})

	it("shows each chat's actions without hover on touch screens", async () => {
		const { w } = await mountPage()
		expect(w.find('[data-part="vecto.ai.chat.actions"]').classes()).toContain(
			"[@media(hover:none)]:opacity-100",
		)
		w.unmount()
	})

	it("clears a draft when reopening a chat the panel started before this page opened (Codex)", async () => {
		// Started from the panel on another page: the store remembers it, this page never saw it happen.
		useChat().lastSent = { conversation: "c1", count: 1, started: true }
		const { w } = await mountPage()
		await w.find("textarea").setValue("For a new chat")
		await w.findAll('[data-part="vecto.ai.chat"]')[0].find("button").trigger("click")
		await flushPromises()
		expect(useChat().conversation?.name).toBe("c1")
		expect((w.find("textarea").element as HTMLTextAreaElement).value).toBe("")
		w.unmount()
	})

	it("the latest click wins while another chat is opening (Codex)", async () => {
		const { w } = await mountPage()
		await w.findAll('[data-part="vecto.ai.chat"]')[0].find("button").trigger("click")
		await flushPromises()
		const base = api.get.getMockImplementation()!
		let slow: (v: unknown) => void = () => {}
		api.get.mockImplementation((method: string, args: Record<string, unknown> = {}) =>
			method === "vecto.api.chat.conversation" && args.name === "c2"
				? new Promise((res) => (slow = res))
				: base(method, args),
		)
		await w.findAll('[data-part="vecto.ai.chat"]')[1].find("button").trigger("click")
		await w.findAll('[data-part="vecto.ai.chat"]')[0].find("button").trigger("click") // back to c1 meanwhile
		await flushPromises()
		slow({ ...structuredClone(CHAT), name: "c2", title: "Exceptions and rates" })
		await flushPromises()
		expect(useChat().conversation?.name).toBe("c1")
		w.unmount()
	})

	it("turns Show More off while a new search is read, so a failed one can't page the old (Codex)", async () => {
		vi.useFakeTimers()
		const many = Array.from({ length: 31 }, (_, i) => ({
			name: `c${i + 1}`,
			title: `Chat ${i + 1}`,
			last_message_at: "2026-01-02 10:00:00",
			model: "m1",
		}))
		api.get.mockImplementation(async (method: string, args: Record<string, unknown> = {}) => {
			if (method === "vecto.api.chat.status") return READY
			if (method === "vecto.api.chat.conversations") {
				if (args.query) throw new Error("Failed to fetch")
				return { items: many.slice(0, 30), next_cursor: "30", has_more: true }
			}
			throw new Error(`unexpected ${method}`)
		})
		const router = makeRouter()
		await router.push("/ai")
		const w = mount(VectoAi, { global: { plugins: [router] }, attachTo: document.body })
		await flushPromises()
		expect(w.findAll("button").some((b) => b.text() === "Show More")).toBe(true)
		await w.find('input[type="search"]').setValue("late")
		await vi.advanceTimersByTimeAsync(300)
		await flushPromises()
		expect(w.findAll("button").some((b) => b.text() === "Show More")).toBe(false)
		w.unmount()
	})

	it("names the open chat in the breadcrumb at a Space URL too (Codex)", async () => {
		const { w, router } = await mountPage()
		await useChat().open("c1")
		await flushPromises()
		expect(recordTitle.value).toEqual({ path: "/ai", title: "Uncovered pickups this week" })
		await router.push("/s/vecto/p/ai")
		await flushPromises()
		expect(recordTitle.value).toEqual({ path: "/s/vecto/p/ai", title: "Uncovered pickups this week" })
		w.unmount()
	})

	it("opens the chats as a drawer below the md width, closed again when a chat opens", async () => {
		const { w } = await mountPage()
		const rail = () => w.find('[data-part="vecto.ai.chats"]')
		expect(rail().classes()).toContain("hidden")
		const toggle = document.querySelector('[data-part="vecto.ai.chats.toggle"]') as HTMLButtonElement
		expect(toggle.getAttribute("aria-expanded")).toBe("false")
		toggle.click()
		await flushPromises()
		expect(rail().classes()).not.toContain("hidden")
		expect(toggle.getAttribute("aria-expanded")).toBe("true")
		await w.findAll('[data-part="vecto.ai.chat"] button')[0].trigger("click")
		await flushPromises()
		expect(rail().classes()).toContain("hidden")
		w.unmount()
	})

	it("searches chats by title", async () => {
		vi.useFakeTimers()
		const { w } = await mountPage()
		await w.find('input[type="search"]').setValue("rates")
		await vi.advanceTimersByTimeAsync(300)
		await flushPromises()
		expect(api.get).toHaveBeenCalledWith(
			"vecto.api.chat.conversations",
			expect.objectContaining({ query: "rates" }),
		)
		expect(chatsList(w)).toEqual(["Exceptions and rates"])
		w.unmount()
	})

	it("says when no chat matches, and when there are none", async () => {
		const { w } = await mountPage([])
		expect(w.find('[data-part="vecto.ai.chats.empty"]').text()).toContain("No chats yet")
		w.unmount()
	})

	it("shows an error with Try Again when the chats can't be read", async () => {
		let fail = true
		api.get.mockImplementation(async (method: string) => {
			if (method === "vecto.api.chat.status") return READY
			if (method === "vecto.api.chat.conversations") {
				if (fail) throw new Error("Failed to fetch")
				return { items: ROWS, next_cursor: null, has_more: false }
			}
			throw new Error(`unexpected ${method}`)
		})
		const router = makeRouter()
		await router.push("/ai")
		const w = mount(VectoAi, { global: { plugins: [router] }, attachTo: document.body })
		await flushPromises()
		const rail = w.find('[data-part="vecto.ai.chats"]')
		expect(rail.find('[role="alert"]').text()).toContain("Failed to fetch")
		fail = false
		await rail
			.findAll("button")
			.find((b) => b.text() === "Try Again")!
			.trigger("click")
		await flushPromises()
		expect(chatsList(w)).toEqual(["Uncovered pickups this week", "Exceptions and rates"])
		w.unmount()
	})

	it("renames a chat through the preview, with the new title", async () => {
		const { w } = await mountPage()
		await w.find('[data-menu="Rename"]').trigger("click")
		const dialog = w.find('[data-dialog="vecto.api.chat.rename"]')
		expect(dialog.exists()).toBe(true)
		await dialog.find("input").setValue("Pickups to cover")
		expect(JSON.parse(w.find('[data-dialog="vecto.api.chat.rename"]').attributes("data-args")!)).toEqual({
			name: "c1",
			title: "Pickups to cover",
		})
		await w.find("[data-confirm]").trigger("click")
		await flushPromises()
		expect(chatsList(w)[0]).toBe("Pickups to cover")
		w.unmount()
	})

	it("deletes a chat through the preview; deleting the open one starts a new chat", async () => {
		const { w } = await mountPage()
		await useChat().open("c1")
		await flushPromises()
		await w.find('[data-menu="Delete"]').trigger("click")
		expect(JSON.parse(w.find('[data-dialog="vecto.api.chat.delete"]').attributes("data-args")!)).toEqual({
			name: "c1",
		})
		await w.find("[data-confirm]").trigger("click")
		await flushPromises()
		expect(useChat().conversation).toBeNull()
		w.unmount()
	})

	it("asks without replacing the chat's page context", async () => {
		const { w } = await mountPage()
		await useChat().open("c1")
		await flushPromises()
		api.post.mockResolvedValue({ ok: true, conversation: "c1", message: "a2" })
		await w.find("textarea").setValue("And next week?")
		await w.find("textarea").trigger("keydown", { key: "Enter" })
		await flushPromises()
		expect(api.post).toHaveBeenCalledWith(
			"vecto.api.chat.send",
			expect.objectContaining({ text: "And next week?", conversation: "c1" }),
		)
		const sent = api.post.mock.calls.find((c) => c[0] === "vecto.api.chat.send")![1]
		expect(sent.page_context ?? null).toBeNull()
		w.unmount()
	})

	it("New Chat starts a chat; it's off until Vecto AI is set up", async () => {
		const { w } = await mountPage()
		await useChat().open("c1")
		await flushPromises()
		const button = () => document.querySelector('[data-part="vecto.ai.new"]') as HTMLButtonElement
		button().click()
		await flushPromises()
		expect(useChat().conversation).toBeNull()
		expect(w.find('[data-part="vecto.chat.welcome"]').exists()).toBe(true)
		w.unmount()

		const off = await mountPage(ROWS, { ...READY, ready: false, reason: "Off." })
		expect(button().disabled).toBe(true)
		expect(off.w.find('[data-part="vecto.chat.not-set-up"]').exists()).toBe(true)
		off.w.unmount()
	})
})
