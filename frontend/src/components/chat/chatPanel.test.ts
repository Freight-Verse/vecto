// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { createMemoryHistory, createRouter } from "vue-router"
import { defineComponent, h } from "vue"
import type { ChatStatus, Conversation } from "@/chat"

// Frappe UI's source doesn't load under Vitest (extensionless ESM imports): stand-ins that keep what the person sees
// and does, the labels, the text box and its keys.
vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	return {
		Button: dc({
			inheritAttrs: false,
			props: { label: String, disabled: Boolean, loading: Boolean, href: String },
			setup:
				(p, { attrs, slots }) =>
				() =>
					p.href
						? h("a", { ...attrs, href: p.href }, p.label)
						: h("button", { ...attrs, disabled: p.disabled || p.loading }, [slots.prefix?.(), p.label]),
		}),
		Textarea: dc({
			inheritAttrs: false,
			props: { modelValue: String, placeholder: String, disabled: Boolean },
			emits: ["update:modelValue"],
			setup:
				(p, { attrs, emit }) =>
				() =>
					h("textarea", {
						...attrs,
						value: p.modelValue ?? "",
						placeholder: p.placeholder,
						disabled: p.disabled,
						onInput: (e: Event) => emit("update:modelValue", (e.target as HTMLTextAreaElement).value),
					}),
		}),
		Dropdown: dc({
			setup:
				(_p, { slots }) =>
				() =>
					h("div", slots.default?.()),
		}),
		Tooltip: dc({
			setup:
				(_p, { slots }) =>
				() =>
					h("div", slots.default?.()),
		}),
		toast: { success: vi.fn(), error: vi.fn() },
		upload: files.upload,
	}
})
const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
const files = vi.hoisted(() => ({ upload: vi.fn() }))
vi.mock("@/api", async (importOriginal) => ({ ...(await importOriginal<object>()), ...api }))
vi.mock("@/realtime/socket", async () => {
	const { ref } = await import("vue")
	return { status: ref("live"), onEvent: () => () => {}, onConnect: () => () => {} }
})

import AssistantPanel from "@/components/shell/AssistantPanel.vue"
import { useChat } from "@/stores/chat"
import { useSession } from "@/stores/session"
import { useSpace } from "@/stores/space"

const READY: ChatStatus = {
	ready: true,
	reason: null,
	models: [{ name: "m1", title: "Model One", provider: "anthropic" }],
	default: "m1",
	can_manage: false,
	max_tool_calls: 10,
	max_tokens: 8000,
	tokens_today: 12400,
}
const OFF = (canManage: boolean): ChatStatus => ({
	...READY,
	ready: false,
	reason: "Vecto AI chat is off. A TMS Admin turns on Chat Sends Data to the Provider.",
	models: [],
	default: null,
	can_manage: canManage,
})

function makeRouter() {
	const page = defineComponent({ render: () => h("div") })
	return createRouter({
		history: createMemoryHistory(),
		routes: [
			{ path: "/", component: page },
			{ path: "/loads", name: "loads", component: page },
			{ path: "/settings/vecto", name: "settings-vecto", component: page },
			{ path: "/ai-audit-log", name: "ai-audit-log", component: page },
			{ path: "/s/:spaceId/p/:pageSlug", name: "space-page", component: page },
		],
	})
}

/** The panel with chat status `status`, chats `recent`, and (opened) one chat. */
// Suggested actions (brief 0051): what the server returns for the Loads page.
const ACTIONS = [
	{
		name: "a1",
		label: "Summarize exceptions",
		prompt: "Summarize the exceptions in {view}.",
		kind: "Ask",
		send: "Send",
	},
	{ name: "a2", label: "Price a lane", prompt: "Price a load from … to ….", kind: "Ask", send: "Fill In" },
	{ name: "a3", label: "Tender", prompt: "Tender the best load.", kind: "Change", send: "Send" },
]

async function panel(status: ChatStatus, open: Conversation | null = null, path = "/loads") {
	api.get.mockImplementation(async (method: string) => {
		if (method === "vecto.api.chat.status") return status
		if (method === "vecto.api.chat.conversations")
			return {
				items: [{ name: "c9", title: "Late carriers this month", last_message_at: null, model: "m1" }],
			}
		if (method === "vecto.api.chat.conversation") return open
		if (method === "vecto.api.ai_actions.for_page") return { actions: ACTIONS, can_manage: false }
		throw new Error(`unexpected ${method}`)
	})
	const router = makeRouter()
	await router.push(path)
	const w = mount(AssistantPanel, {
		props: {
			width: 384,
			fullScreen: false,
			overlay: false,
			lockedBy: "Dispatcher",
			locked: { open: false, fullScreen: false, width: false },
		},
		global: { plugins: [router] },
		attachTo: document.body,
	})
	await flushPromises()
	if (open) {
		await useChat().open(open.name)
		await flushPromises()
	}
	return { w, router }
}

beforeEach(() => {
	setActivePinia(createPinia())
	api.get.mockReset()
	api.post.mockReset()
	useSession().boot = { full_name: "Anupam Kumar" } as never
	// The sidebar's Loads item: the welcome's "Try on Loads" and the page Vecto AI is told about.
	useSpace().space = {
		id: "vecto",
		pages: [{ id: "loads", slug: "loads", title: "Loads", legacy_path: "/loads", blocks: [] }],
		navigation: [
			{ section: "Operations", items: [{ id: "nav-loads", label: "Loads", page: "loads", icon: "loads" }] },
		],
	} as never
})

describe("Not Set Up", () => {
	it("sends a TMS Admin to Settings → Vecto AI", async () => {
		const { w, router } = await panel(OFF(true))
		const screen = w.find('[data-part="vecto.chat.not-set-up"]')
		expect(screen.text()).toContain("Set Up Vecto AI")
		expect(screen.text()).toContain("Chat Sends Data to the Provider")
		await screen.find('[data-part="vecto.chat.not-set-up.settings"]').trigger("click")
		await flushPromises()
		expect(router.currentRoute.value.path).toBe("/settings/vecto")
		expect(w.find("textarea").attributes("disabled")).toBeDefined()
		w.unmount()
	})

	it("tells others who turns it on, with no Settings button", async () => {
		const { w } = await panel(OFF(false))
		const screen = w.find('[data-part="vecto.chat.not-set-up"]')
		expect(screen.text()).toContain("Vecto AI Isn't On Yet")
		expect(screen.text()).toContain("A TMS Admin turns it on")
		expect(screen.find('[data-part="vecto.chat.not-set-up.settings"]').exists()).toBe(false)
		expect(w.find("textarea").attributes("disabled")).toBeDefined()
		expect(api.post).not.toHaveBeenCalled()
		w.unmount()
	})
})

describe("the welcome", () => {
	it("saves a Space address as its page, so the Vecto AI page offers that page's actions", async () => {
		const { w } = await panel(READY, null, "/s/vecto/p/loads")
		expect(api.get).toHaveBeenCalledWith("vecto.api.ai_actions.for_page", { page: "loads" })
		api.post.mockResolvedValue({ ok: true, conversation: "c1", message: "a1" })
		await w.findAll('[data-part="vecto.chat.welcome.prompt"]')[0].trigger("click")
		await flushPromises()
		expect(api.post).toHaveBeenCalledWith(
			"vecto.api.chat.send",
			expect.objectContaining({ page_context: expect.objectContaining({ route: "loads" }) }),
		)
		w.unmount()
	})

	it("holds a welcome question at the daily limit, as the message box does (Codex)", async () => {
		const { w } = await panel({ ...READY, daily_limit: 100, company_tokens_today: 100 })
		await w.findAll('[data-part="vecto.chat.welcome.prompt"]')[0].trigger("click")
		await flushPromises()
		expect(api.post).not.toHaveBeenCalled()
		w.unmount()
	})

	it("greets, offers this page's questions and recent chats; a question asks in a new chat", async () => {
		const { w } = await panel(READY)
		const welcome = w.find('[data-part="vecto.chat.welcome"]')
		expect(welcome.text()).toContain("Hi Anupam")
		expect(welcome.text()).toContain("Try on Loads")
		const prompts = w.findAll('[data-part="vecto.chat.welcome.prompt"]')
		expect(prompts.map((p) => p.text())).toEqual([
			"Summarize the exceptions in Loads.",
			"Price a load from … to ….",
			"Tender the best load.",
		])
		expect(api.get).toHaveBeenCalledWith("vecto.api.ai_actions.for_page", { page: "loads" })
		expect(w.find('[data-part="vecto.chat.welcome.recent"]').text()).toContain("Late carriers this month")
		expect(w.find('[data-part="vecto.chat.tokens"]').text()).toContain("12,400")

		api.post.mockResolvedValue({ ok: true, conversation: "c1", message: "a1" })
		await prompts[0].trigger("click")
		await flushPromises()
		expect(api.post).toHaveBeenCalledWith(
			"vecto.api.chat.send",
			expect.objectContaining({
				text: "Summarize the exceptions in Loads.",
				conversation: null,
				page_context: { route: "loads", label: "Loads" },
			}),
		)
		expect(w.find('[data-part="vecto.chat.thread"]').exists()).toBe(true)
		expect(w.find('[data-part="vecto.chat.stop"]').exists()).toBe(true)
		w.unmount()
	})

	it("Try Again opens the recent chat that failed to open, not the welcome", async () => {
		const { w } = await panel(READY)
		api.get.mockRejectedValueOnce(new Error("Failed to fetch"))
		await w.find('[data-part="vecto.chat.welcome.recent"]').trigger("click")
		await flushPromises()
		api.get.mockClear()
		await w
			.findAll("button")
			.find((b) => b.text() === "Try Again")!
			.trigger("click")
		await flushPromises()
		expect(api.get).toHaveBeenCalledWith("vecto.api.chat.conversation", { name: "c9" })
		// A chat that can't be opened at all: New Chat leaves it.
		await w.find('[data-part="vecto.chat.error.new"]').trigger("click")
		expect(w.find('[data-part="vecto.chat.welcome"]').exists()).toBe(true)
		w.unmount()
	})

	it("Enter sends what the person typed; Shift+Enter doesn't", async () => {
		const { w } = await panel(READY)
		api.post.mockResolvedValue({ ok: true, conversation: "c1", message: "a1" })
		const box = w.find("textarea")
		await box.setValue("Which loads are late?")
		await box.trigger("keydown", { key: "Enter", shiftKey: true })
		expect(api.post).not.toHaveBeenCalled()
		await box.trigger("keydown", { key: "Enter" })
		await flushPromises()
		expect(api.post).toHaveBeenCalledWith(
			"vecto.api.chat.send",
			expect.objectContaining({ text: "Which loads are late?" }),
		)
		expect((w.find("textarea").element as HTMLTextAreaElement).value).toBe("")
		w.unmount()
	})
})

describe("the composer", () => {
	it("keeps a draft typed while the question was on its way", async () => {
		const { w } = await panel(READY)
		let answer!: (v: unknown) => void
		api.post.mockReturnValueOnce(new Promise((r) => (answer = r)))
		const box = w.find("textarea")
		await box.setValue("Which loads are late?")
		await box.trigger("keydown", { key: "Enter" })
		await box.setValue("And which carriers?")
		answer({ ok: true, conversation: "c1", message: "a1" })
		await flushPromises()
		expect((w.find("textarea").element as HTMLTextAreaElement).value).toBe("And which carriers?")
		w.unmount()
	})
})

describe("a chat", () => {
	const chatWith = (over: Partial<Conversation["messages"][number]> = {}): Conversation => ({
		name: "c1",
		title: "Uncovered pickups",
		model: "m1",
		page_context: {},
		messages: [
			{
				name: "q1",
				role: "user",
				status: "done",
				content: "Which pickups are uncovered?",
				parts: [],
				error_code: null,
				model: null,
				time: "",
				tool_calls: 0,
			},
			{
				name: "a1",
				role: "assistant",
				status: "done",
				content: "One load has no carrier.",
				parts: [
					{ type: "step", tool: "vecto_load_search", ok: true, code: null },
					{ type: "step", tool: "vecto_rate_update", ok: false, code: "NOT_PERMITTED" },
					{ type: "text", text: "One load has **no carrier**." },
					{
						type: "preview",
						tool: "vecto_tender_create",
						method: "vecto.api.tender.create",
						label: "Tender Load",
						args: { load: "L-00042", idempotency_key: "k1" },
						preview: {
							changes: [
								{ doctype: "Load Order", name: "L-00042", field: "carrier_cost", from: null, to: 1850 },
							],
							money: { currency: "USD", sell_delta: null, buy_delta: 1850, margin_delta: -1850 },
							notifications: ["The carrier gets the tender by email."],
						},
						about: { doctype: "Load Order", title: "L-00042" },
						outcome: null,
					},
				],
				error_code: null,
				model: "m1",
				time: "",
				tool_calls: 2,
				...over,
			},
		],
	})

	it("shows the tools, the text and the preview; the card's button commits it and says Done", async () => {
		const { w } = await panel(READY, chatWith())
		const steps = w.find('[data-part="vecto.chat.steps"]')
		expect(steps.text()).toContain("vecto_load_search")
		expect(steps.text()).toContain("not allowed for your role")
		expect(steps.find("a").attributes("href")).toBe("/ai-audit-log?chat=a1")
		expect(w.find('[data-part="vecto.chat.text"]').html()).toContain("<strong>no carrier</strong>")
		const card = w.find('[data-part="vecto.chat.preview"]')
		expect(card.text()).toContain("Preview · nothing has changed yet")
		expect(card.text()).toContain("Carrier Cost")
		expect(card.text()).toContain("1850")
		expect(card.text()).toContain("The carrier gets the tender by email.")
		const money = card.find('[data-part="vecto.chat.preview.money"]').text()
		expect(money).toContain("Buy")
		expect(money).toContain("+$1,850")
		expect(money).toContain("−$1,850")
		expect(money).not.toContain("Sell")
		expect(card.find('[data-part="vecto.chat.preview.about"]').text()).toBe("On Load Order L-00042")
		expect(w.text()).toContain("Model One · 2 tools")

		api.post.mockResolvedValue({ ok: true, outcome: "confirmed" })
		await card.find('[data-part="vecto.chat.preview.confirm"]').trigger("click")
		await flushPromises()
		expect(api.post.mock.calls.find((c) => c[0] === "vecto.api.chat.confirm_preview")?.[1]).toMatchObject({
			part: 3,
			dry_run: false,
		})
		expect(w.find('[data-part="vecto.chat.preview"]').text()).toContain("Done")
		expect(w.find('[data-part="vecto.chat.preview.confirm"]').exists()).toBe(false)
		w.unmount()
	})

	it("a problem keeps what was said, and Try Again asks the same question again", async () => {
		const { w } = await panel(
			READY,
			chatWith({
				status: "failed",
				error_code: "PROVIDER_BUSY",
				parts: [
					{ type: "text", text: "Checking carriers…" },
					{ type: "problem", code: "PROVIDER_BUSY", message: "The provider is busy. Try again shortly." },
				],
			}),
		)
		const problem = w.find('[data-part="vecto.chat.problem"]')
		expect(problem.text()).toContain("The provider is busy right now")
		expect(w.text()).toContain("Checking carriers…")
		api.post.mockResolvedValue({ ok: true, conversation: "c1", message: "a2" })
		await problem.find("button").trigger("click")
		await flushPromises()
		expect(api.post).toHaveBeenCalledWith(
			"vecto.api.chat.send",
			expect.objectContaining({ text: "Which pickups are uncovered?", conversation: "c1" }),
		)
		w.unmount()
	})

	it("New Chat brings the welcome back", async () => {
		const { w } = await panel(READY, chatWith())
		await w.find('[data-part="vecto.chat.new"]').trigger("click")
		expect(w.find('[data-part="vecto.chat.welcome"]').exists()).toBe(true)
		w.unmount()
	})
})

describe("today's company tokens used up (board 128)", () => {
	const SPENT: ChatStatus = {
		...READY,
		models: [
			{ name: "m1", title: "Model One", provider: "anthropic" },
			{ name: "own:anthropic:x", title: "My Model", provider: "anthropic", own: true },
		],
		company_tokens_today: 200000,
		daily_limit: 200000,
	}

	it("shows the banner, holds company questions, and Use My Models still answers", async () => {
		const { w } = await panel(SPENT)
		expect(w.find('[data-part="vecto.chat.limit"]').text()).toContain("They reset at midnight")
		await w.find("textarea").setValue("Which loads are late?")
		await w.find("textarea").trigger("keydown", { key: "Enter" })
		expect(api.post).not.toHaveBeenCalled()
		expect(w.find('[data-part="vecto.chat.send"]').attributes("disabled")).toBeDefined()
		await w.find('[data-part="vecto.chat.limit.own"]').trigger("click")
		expect(useChat().chosenModel).toBe("own:anthropic:x")
		expect(w.find('[data-part="vecto.chat.limit"]').exists()).toBe(false)
		w.unmount()
	})

	it("still sends the same question again when its reply was lost", async () => {
		const { w } = await panel(SPENT)
		const body = { question: "Which loads are late?", idempotency_key: "k1" }
		useChat().pending = { text: "Which loads are late?", key: "k1", body }
		api.post.mockResolvedValue({ ok: true, replayed: true, message: "m1", conversation: "c1" })
		await w.find("textarea").setValue("Which loads are late?")
		await w.find("textarea").trigger("keydown", { key: "Enter" })
		await flushPromises()
		expect(api.post).toHaveBeenCalledWith(
			"vecto.api.chat.send",
			expect.objectContaining({ idempotency_key: "k1" }),
		)
		w.unmount()
	})

	it("offers no own model when the person has none, and hides under the limit", async () => {
		const { w } = await panel({ ...SPENT, models: READY.models })
		expect(w.find('[data-part="vecto.chat.limit.own"]').exists()).toBe(false)
		expect(w.find('[data-part="vecto.chat.limit.ask"]').exists()).toBe(true)
		w.unmount()
		const under = await panel({ ...SPENT, company_tokens_today: 199999 })
		expect(under.w.find('[data-part="vecto.chat.limit"]').exists()).toBe(false)
		under.w.unmount()
	})

	it("reads the counts again each minute, so midnight or a raised limit clears it", async () => {
		vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] }) // promises and timeouts stay real
		try {
			const { w } = await panel(SPENT)
			expect(w.find('[data-part="vecto.chat.limit"]').exists()).toBe(true)
			const real = api.get.getMockImplementation()!
			// The site's day changed: the next read says nothing is used yet.
			api.get.mockImplementation(async (method: string, ...rest: unknown[]) =>
				method === "vecto.api.chat.status" ? { ...SPENT, company_tokens_today: 0 } : real(method, ...rest),
			)
			vi.advanceTimersByTime(60_000)
			await flushPromises()
			expect(w.find('[data-part="vecto.chat.limit"]').exists()).toBe(false)
			w.unmount()
		} finally {
			vi.useRealTimers()
		}
	})

	it("a DAILY_LIMIT refusal brings the banner instead of an error line", async () => {
		const status = { ...SPENT, company_tokens_today: 10 }
		const { w } = await panel(status)
		status.company_tokens_today = 200000 // the server's count once the limit is reached
		const { ApiError } = await import("@/api")
		api.post.mockRejectedValue(
			// A write tool's ok: false answer (its result), as the api module throws it.
			new ApiError([{ code: "DAILY_LIMIT", message: "used up", hint: "" }], { ok: false }),
		)
		await w.find("textarea").setValue("Which loads are late?")
		await w.find("textarea").trigger("keydown", { key: "Enter" })
		await flushPromises()
		expect(w.find('[data-part="vecto.chat.limit"]').exists()).toBe(true)
		expect(useChat().sendError).toBeNull()
		w.unmount()
	})
})

describe("files in chat (boards 130, 131)", () => {
	const READS: ChatStatus = {
		...READY,
		models: [{ name: "m1", title: "Model One", provider: "anthropic", reads_files: true }],
	}
	const pick = async (w: Awaited<ReturnType<typeof panel>>["w"], list: File[]) => {
		const input = w.find('[data-part="vecto.chat.attach.input"]')
		Object.defineProperty(input.element, "files", { value: list, configurable: true })
		await input.trigger("change")
		await flushPromises()
	}
	const pdf = (name = "RateCon_Ridgeline.pdf", size = 184 * 1024) =>
		new File([new Uint8Array(size)], name, { type: "application/pdf" })

	beforeEach(() => {
		files.upload.mockReset()
	})

	it("uploads a picked file as a private chat upload and sends it with the question", async () => {
		const { w } = await panel(READS)
		files.upload.mockResolvedValue({ name: "file1", file_url: "/private/files/ratecon.pdf", file_name: "x" })
		api.post.mockResolvedValue({ ok: true, conversation: "c1", message: "a1" })
		await pick(w, [pdf()])
		expect(files.upload).toHaveBeenCalledWith(expect.any(File), {
			private: true,
			folder: "Home/Vecto AI",
			fieldname: "vecto_chat_upload", // marks it as a chat upload
		})
		// It travels under a unique name, so two people's RateCon.pdf can't mix in Frappe's upload (Codex).
		expect(files.upload.mock.calls[0][0].name).toMatch(/^vcu[0-9a-f]{10}_RateCon_Ridgeline\.pdf$/)
		const chip = w.find('[data-part="vecto.chat.file"]')
		expect(chip.text()).toContain("RateCon_Ridgeline.pdf")
		expect(chip.text()).toContain("184 KB")
		await w.find("textarea").setValue("Create a load from this rate confirmation")
		await w.find('[data-part="vecto.chat.send"]').trigger("click")
		await flushPromises()
		expect(api.post).toHaveBeenCalledWith(
			"vecto.api.chat.send",
			expect.objectContaining({ files: ["file1"] }),
		)
		// The box empties, and the question shows its file (board 130).
		expect(w.findAll('[data-part="vecto.chat.file"]')).toHaveLength(0)
		const sent = w.find('[data-part="vecto.chat.question.file"]')
		expect(sent.text()).toContain("RateCon_Ridgeline.pdf")
		expect(sent.find("a").attributes("href")).toBe("/private/files/ratecon.pdf")
		expect(sent.find("a").attributes("target")).toBe("_blank")
		w.unmount()
	})

	it("a retry after a lost reply sends only the same files; removing one makes it a new request (Codex)", async () => {
		const { w } = await panel(READS)
		files.upload.mockResolvedValue({ name: "file1", file_url: "/private/files/a.pdf" })
		api.post.mockRejectedValueOnce(new Error("network"))
		await pick(w, [pdf()])
		await w.find("textarea").setValue("Read it")
		await w.find('[data-part="vecto.chat.send"]').trigger("click")
		await flushPromises()
		const first = api.post.mock.calls[0][1]
		expect(first.files).toEqual(["file1"])
		await w.find('[data-part="vecto.chat.file"] button').trigger("click") // the person removes the file
		api.post.mockResolvedValueOnce({ ok: true, conversation: "c1", message: "a1" })
		await w.find('[data-part="vecto.chat.send"]').trigger("click")
		await flushPromises()
		const second = api.post.mock.calls[1][1]
		expect(second.files).toBeUndefined()
		expect(second.idempotency_key).not.toBe(first.idempotency_key)
		w.unmount()
	})

	it("a file added while the question was on its way stays in the box (Codex)", async () => {
		const { w } = await panel(READS)
		files.upload.mockImplementation(async (f: File) => ({
			name: f.name,
			file_url: `/private/files/${f.name}`,
		}))
		let answer!: (v: unknown) => void
		api.post.mockReturnValueOnce(new Promise((r) => (answer = r)))
		await pick(w, [pdf("first.pdf", 10)])
		await w.find("textarea").setValue("Read it")
		await w.find('[data-part="vecto.chat.send"]').trigger("click")
		await pick(w, [pdf("second.pdf", 10)])
		answer({ ok: true, conversation: "c1", message: "a1" })
		await flushPromises()
		const chips = w.findAll('[data-part="vecto.chat.file"]').map((c) => c.text())
		expect(chips).toHaveLength(1)
		expect(chips[0]).toContain("second.pdf")
		w.unmount()
	})

	it("shows why a file is refused, uploads nothing for it, and Send waits until it's removed", async () => {
		const { w } = await panel(READS)
		await pick(w, [new File(["x"], "notes.docx", { type: "application/msword" })])
		expect(files.upload).not.toHaveBeenCalled()
		expect(w.find('[data-part="vecto.chat.file"]').text()).toContain("Only PDFs and images")
		await w.find("textarea").setValue("Read it")
		expect(w.find('[data-part="vecto.chat.send"]').attributes("disabled")).toBeDefined()
		await w.find('[data-part="vecto.chat.file"] button').trigger("click")
		expect(w.find('[data-part="vecto.chat.send"]').attributes("disabled")).toBeUndefined()
		w.unmount()
	})

	it("takes at most five files a question", async () => {
		const { w } = await panel(READS)
		files.upload.mockImplementation(async (f: File) => ({
			name: f.name,
			file_url: `/private/files/${f.name}`,
		}))
		await pick(
			w,
			[1, 2, 3, 4, 5, 6].map((i) => pdf(`f${i}.pdf`, 10)),
		)
		const chips = w.findAll('[data-part="vecto.chat.file"]')
		expect(chips).toHaveLength(6)
		expect(chips[5].text()).toContain("At most 5 files")
		expect(files.upload).toHaveBeenCalledTimes(5)
		w.unmount()
	})

	it("a model that doesn't read files says so and holds the question", async () => {
		const { w } = await panel(READY) // Model One isn't marked Reads Files
		files.upload.mockResolvedValue({ name: "file1", file_url: "/private/files/a.pdf" })
		await pick(w, [pdf()])
		expect(w.find('[data-part="vecto.chat.files.problem"]').text()).toContain("doesn't read files")
		await w.find("textarea").setValue("Read it")
		expect(w.find('[data-part="vecto.chat.send"]').attributes("disabled")).toBeDefined()
		w.unmount()
	})

	// A chat whose question brought a file.
	const withFile = (): Conversation => ({
		name: "c1",
		title: "Rate confirmation",
		model: "m1",
		page_context: {},
		messages: [
			{
				name: "q1",
				role: "user",
				status: "done",
				content: "Read it",
				parts: [{ type: "file", file: "f1", file_name: "a.pdf", size: 10, url: "/private/files/a.pdf" }],
				error_code: null,
				model: null,
				time: "",
				tool_calls: 0,
			},
		],
	})

	it("a chat with files on a model that can't read them says so, even with nothing new attached (Codex)", async () => {
		const { w } = await panel(READY, withFile()) // Model One isn't marked Reads Files
		expect(w.find('[data-part="vecto.chat.files.problem"]').text()).toContain("This chat has files")
		await w.find("textarea").setValue("And the weight?")
		expect(w.find('[data-part="vecto.chat.send"]').attributes("disabled")).toBeDefined()
		w.unmount()
	})

	it("New Chat drops the files picked for the last chat (Codex)", async () => {
		const { w } = await panel(READS, withFile())
		files.upload.mockResolvedValue({ name: "file2", file_url: "/private/files/b.pdf" })
		await pick(w, [pdf("b.pdf", 10)])
		expect(w.findAll('[data-part="vecto.chat.file"]')).toHaveLength(1)
		useChat().newChat()
		await flushPromises()
		expect(w.findAll('[data-part="vecto.chat.file"]')).toHaveLength(0)
		w.unmount()
	})

	it("opening a recent chat from the welcome drops files picked for a new one (Codex)", async () => {
		const { w } = await panel(READS)
		files.upload.mockResolvedValue({ name: "file2", file_url: "/private/files/b.pdf" })
		await pick(w, [pdf("b.pdf", 10)])
		expect(w.findAll('[data-part="vecto.chat.file"]')).toHaveLength(1)
		api.get.mockImplementation(async (method: string) => {
			if (method === "vecto.api.chat.conversation") return withFile()
			if (method === "vecto.api.chat.status") return READS
			return { items: [], actions: [] }
		})
		await useChat().open("c1") // what the welcome's recent chat does
		await flushPromises()
		expect(w.findAll('[data-part="vecto.chat.file"]')).toHaveLength(0)
		w.unmount()
	})

	it("after a failed first send, opening a recent chat still drops the files (Codex)", async () => {
		const { w } = await panel(READS)
		files.upload.mockResolvedValue({ name: "file2", file_url: "/private/files/b.pdf" })
		await pick(w, [pdf("b.pdf", 10)])
		api.post.mockRejectedValueOnce(new Error("network"))
		await w.find("textarea").setValue("Read it")
		await w.find('[data-part="vecto.chat.send"]').trigger("click")
		await flushPromises()
		expect(w.findAll('[data-part="vecto.chat.file"]')).toHaveLength(1) // kept for the retry
		api.get.mockImplementation(async (method: string) => {
			if (method === "vecto.api.chat.conversation") return withFile()
			if (method === "vecto.api.chat.status") return READS
			return { items: [], actions: [] }
		})
		await useChat().open("c1")
		await flushPromises()
		expect(w.findAll('[data-part="vecto.chat.file"]')).toHaveLength(0)
		w.unmount()
	})

	it("uploads one file at a time, so two with one name can't mix (Codex)", async () => {
		const { w } = await panel(READS)
		let running = 0
		let most = 0
		files.upload.mockImplementation(async (f: File) => {
			most = Math.max(most, ++running)
			await new Promise((r) => setTimeout(r, 5))
			running--
			return { name: `${f.name}-${f.size}`, file_url: "/private/files/invoice.pdf" }
		})
		await pick(w, [pdf("invoice.pdf", 10), pdf("invoice.pdf", 20)])
		await new Promise((r) => setTimeout(r, 30))
		await flushPromises()
		expect(most).toBe(1)
		expect(files.upload).toHaveBeenCalledTimes(2)
		w.unmount()
	})

	it("a big drop makes one chip for the files past the limit, not one each (Codex)", async () => {
		const { w } = await panel(READS)
		files.upload.mockImplementation(async (f: File) => ({
			name: f.name,
			file_url: `/private/files/${f.name}`,
		}))
		await pick(
			w,
			Array.from({ length: 40 }, (_, i) => pdf(`f${i}.pdf`, 10)),
		)
		const chips = w.findAll('[data-part="vecto.chat.file"]')
		expect(chips.length).toBeLessThanOrEqual(11)
		expect(chips.at(-1)!.text()).toContain("more files")
		await chips.at(-1)!.find("button").trigger("click") // one click clears them
		expect(w.findAll('[data-part="vecto.chat.file"]').length).toBe(chips.length - 1)
		w.unmount()
	})

	it("files still waiting don't upload once the box has closed (Codex)", async () => {
		const { w } = await panel(READS)
		let finish!: () => void
		files.upload.mockImplementationOnce(
			() => new Promise((r) => (finish = () => r({ name: "f1", file_url: "/private/files/a.pdf" }))),
		)
		files.upload.mockResolvedValue({ name: "f2", file_url: "/private/files/b.pdf" })
		await pick(w, [pdf("a.pdf", 10), pdf("b.pdf", 10), pdf("c.pdf", 10)])
		expect(files.upload).toHaveBeenCalledTimes(1) // the rest wait their turn
		w.unmount()
		finish()
		await flushPromises()
		expect(files.upload).toHaveBeenCalledTimes(1)
	})

	it("a failed upload shows on its chip", async () => {
		const { w } = await panel(READS)
		files.upload.mockImplementation(async () => {
			throw new Error("File too big for the server")
		})
		await pick(w, [pdf()])
		expect(w.find('[data-part="vecto.chat.file"]').text()).toContain("File too big for the server")
		w.unmount()
	})

	it("dropping files on the chat shows the drop zone and attaches them", async () => {
		const { w } = await panel(READS)
		files.upload.mockResolvedValue({ name: "file1", file_url: "/private/files/a.pdf" })
		const aside = w.find("aside")
		const dataTransfer = { types: ["Files"], files: [pdf("BOL_L-00042_signed.pdf")], dropEffect: "" }
		const fire = async (type: string) => {
			const e = new Event(type, { bubbles: true, cancelable: true })
			Object.defineProperty(e, "dataTransfer", { value: dataTransfer })
			aside.element.dispatchEvent(e)
			await flushPromises()
		}
		await fire("dragenter")
		expect(w.find('[data-part="vecto.chat.dropzone"]').text()).toContain("Drop Files to Attach")
		await fire("drop")
		expect(w.find('[data-part="vecto.chat.dropzone"]').exists()).toBe(false)
		expect(w.find('[data-part="vecto.chat.file"]').text()).toContain("BOL_L-00042_signed.pdf")
		w.unmount()
	})

	it("a text drag shows no drop zone", async () => {
		const { w } = await panel(READS)
		const e = new Event("dragenter", { bubbles: true, cancelable: true })
		Object.defineProperty(e, "dataTransfer", { value: { types: ["text/plain"], files: [] } })
		w.find("aside").element.dispatchEvent(e)
		await flushPromises()
		expect(w.find('[data-part="vecto.chat.dropzone"]').exists()).toBe(false)
		w.unmount()
	})
})
