import { beforeEach, describe, expect, it, vi } from "vitest"
import { createPinia, setActivePinia } from "pinia"
import { ApiError } from "@/api"
import type { ChatStatus, Conversation } from "@/chat"

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock("@/api", async (importOriginal) => ({ ...(await importOriginal<object>()), ...api }))
const socket = vi.hoisted(() => ({
	listener: null as ((d: unknown) => void) | null,
	connected: null as (() => void) | null,
}))
vi.mock("@/realtime/socket", async () => {
	const { ref } = await import("vue")
	return {
		status: ref("live"),
		onEvent: (_e: string, l: (d: unknown) => void) => {
			socket.listener = l
			return () => {}
		},
		onConnect: (l: () => void) => {
			socket.connected = l
			return () => {}
		},
	}
})

import { reconcile, useChat } from "./chat"

const READY: ChatStatus = {
	ready: true,
	reason: null,
	models: [
		{ name: "m1", title: "Model One", provider: "anthropic" },
		{ name: "m2", title: "Model Two", provider: "openai" },
	],
	default: "m1",
	can_manage: false,
	max_tool_calls: 10,
	max_tokens: 8000,
	tokens_today: 0,
}

function convo(name: string, over: Partial<Conversation> = {}): Conversation {
	return { name, title: name, model: "m1", page_context: {}, messages: [], ...over }
}

let chat: ReturnType<typeof useChat>
beforeEach(() => {
	setActivePinia(createPinia())
	api.get.mockReset()
	api.post.mockReset()
	chat = useChat()
	chat.status = READY
	chat.start()
})

describe("asking", () => {
	it("keeps the stream that arrives before the send returns, and shows it under the new chat", async () => {
		let answerSend!: (v: unknown) => void
		api.post.mockReturnValueOnce(new Promise((r) => (answerSend = r)))
		api.get.mockResolvedValue({ items: [] })
		const sending = chat.send("Where is L-00042?", { route: "loads" })
		socket.listener!({ conversation: "c1", message: "a1", type: "text", delta: "In " })
		socket.listener!({ conversation: "c1", message: "a1", type: "text", delta: "transit." })
		answerSend({ ok: true, conversation: "c1", message: "a1" })
		expect(await sending).toBe(true)

		expect(api.post).toHaveBeenCalledWith(
			"vecto.api.chat.send",
			expect.objectContaining({ text: "Where is L-00042?", conversation: null, model: "m1", dry_run: false }),
		)
		expect(chat.conversation?.name).toBe("c1")
		expect(chat.messages.map((m) => m.role)).toEqual(["user", "assistant"])
		expect(chat.messages[1].parts).toEqual([{ type: "text", text: "In transit." }])
		expect(chat.answering).toBe(true)
	})

	it("asks again with the same key after a lost answer, so a question is never asked twice", async () => {
		api.post.mockRejectedValueOnce(new Error("Failed to fetch"))
		expect(await chat.send("Where is L-00042?", {})).toBe(false)
		expect(chat.sendError).toContain("won't be asked twice")
		api.post.mockResolvedValueOnce({ ok: true, conversation: "c1", message: "a1" })
		api.get.mockResolvedValue({ items: [] })
		await chat.send("Where is L-00042?", {})
		const keys = api.post.mock.calls.map((c) => (c[1] as { idempotency_key: string }).idempotency_key)
		expect(keys[0]).toBe(keys[1])
	})

	it("drops a refused question's key, and sends the model the person picked", async () => {
		api.post.mockRejectedValueOnce(
			new ApiError([{ code: "BUSY", message: "Vecto AI is still answering." }], { ok: false }),
		)
		await chat.send("One?", {})
		expect(chat.sendError).toBe("Vecto AI is still answering.")
		chat.model = "m2"
		api.post.mockResolvedValueOnce({ ok: true, conversation: "c1", message: "a1" })
		api.get.mockResolvedValue({ items: [] })
		await chat.send("One?", {})
		const [first, second] = api.post.mock.calls.map((c) => c[1] as Record<string, unknown>)
		expect(first.idempotency_key).not.toBe(second.idempotency_key)
		expect(second.model).toBe("m2")
	})

	it("shows and sends the default when choosing a model is off, whatever an earlier chat used", () => {
		chat.model = "m2" // an earlier chat with Model Two
		expect(chat.chosenModel).toBe("m2")
		chat.status = { ...READY, choose: false }
		expect(chat.chosenModel).toBe("m1")
	})

	it("starts a new chat with the default, not the model the last conversation used", () => {
		chat.model = "m2" // the conversation just opened used Model Two
		chat.newChat()
		expect(chat.chosenModel).toBe("m1")
	})
})

describe("the open chat", () => {
	it("keeps only the latest chat opened, and ignores another chat's stream", async () => {
		let slow!: (v: unknown) => void
		api.get.mockReturnValueOnce(new Promise((r) => (slow = r))).mockResolvedValueOnce(convo("c2"))
		const first = chat.open("c1")
		await chat.open("c2")
		slow(convo("c1"))
		await first
		expect(chat.conversation?.name).toBe("c2")

		chat.messages = [
			{
				name: "a2",
				role: "assistant",
				status: "streaming",
				content: "",
				parts: [],
				error_code: null,
				model: "m1",
				time: "",
				tool_calls: 0,
			},
		]
		socket.listener!({ conversation: "c1", message: "a2", type: "text", delta: "Not this one." })
		expect(chat.messages[0].content).toBe("")
		socket.listener!({ conversation: "c2", message: "a2", type: "text", delta: "This one." })
		expect(chat.messages[0].content).toBe("This one.")
	})
})

describe("a preview card", () => {
	const card = {
		type: "preview" as const,
		tool: "vecto_tender_create",
		method: "vecto.api.tender.create",
		label: "Tender Load",
		args: { load: "L-00042", idempotency_key: "k-preview" },
		preview: { changes: [] },
		outcome: null as "confirmed" | "cancelled" | null,
	}
	const message = () => ({
		name: "a1",
		role: "assistant" as const,
		status: "done" as const,
		content: "",
		parts: [{ ...card }],
		error_code: null,
		model: "m1",
		time: "",
		tool_calls: 1,
	})

	it("asks the server to commit it through its own tool, and shows it as confirmed", async () => {
		const m = message()
		api.post.mockResolvedValue({ ok: true, outcome: "confirmed" })
		await chat.confirmCard(m, 0)
		expect(api.post.mock.calls.map((c) => c[0])).toEqual(["vecto.api.chat.confirm_preview"])
		expect(api.post.mock.calls[0][1]).toMatchObject({ message: "a1", part: 0, dry_run: false })
		expect(m.parts[0].outcome).toBe("confirmed")
	})

	it("after a lost answer, the button tries again with the same key; a refusal says why", async () => {
		const m = message()
		api.post.mockRejectedValueOnce(new Error("Failed to fetch"))
		await chat.confirmCard(m, 0)
		expect(chat.card("a1", 0)).toMatchObject({ uncertain: true })
		expect(m.parts[0].outcome).toBeNull()
		api.post.mockResolvedValue({ ok: true, outcome: "confirmed" })
		await chat.confirmCard(m, 0)
		const keys = api.post.mock.calls.map((c) => (c[1] as { idempotency_key: string }).idempotency_key)
		expect(keys[0]).toBeTruthy()
		expect(keys[1]).toBe(keys[0])
		expect(m.parts[0].outcome).toBe("confirmed")

		const other = message()
		api.post.mockReset()
		api.post.mockRejectedValueOnce(
			new ApiError([{ code: "RECORD_CHANGED", message: "Someone changed it.", hint: "Ask again." }], {
				ok: false,
			}),
		)
		chat.cards = {}
		await chat.confirmCard(other, 0)
		expect(chat.card("a1", 0)).toMatchObject({ uncertain: false, error: "Someone changed it. Ask again." })
		expect(other.parts[0].outcome).toBeNull()
	})

	it("Cancel records it as cancelled and changes nothing else", async () => {
		const m = message()
		api.post.mockResolvedValue({ ok: true })
		await chat.cancelCard(m, 0)
		expect(api.post).toHaveBeenCalledTimes(1)
		expect(api.post.mock.calls[0][1]).toMatchObject({ outcome: "cancelled" })
		expect(m.parts[0].outcome).toBe("cancelled")
	})
})

describe("review fixes", () => {
	const answer = (status: "streaming" | "done", text = "") => ({
		name: "a1",
		role: "assistant" as const,
		status,
		content: text,
		parts: text ? [{ type: "text" as const, text }] : [],
		error_code: null,
		model: "m1",
		time: "",
		tool_calls: 0,
	})

	it("a replayed send reads the chat instead of waiting for events that already went", async () => {
		api.post.mockResolvedValueOnce({ ok: true, replayed: true, conversation: "c1", message: "a1" })
		api.get.mockImplementation(async (method: string) =>
			method === "vecto.api.chat.conversation"
				? convo("c1", { messages: [answer("done", "In transit.")] })
				: { items: [] },
		)
		await chat.send("Where is L-00042?", {})
		expect(chat.messages.map((m) => m.status)).toEqual(["done"])
		expect(chat.answering).toBe(false)
	})

	it("a read from before the stream finished doesn't put a done answer back to streaming", async () => {
		chat.show(convo("c1", { messages: [answer("done", "In transit.")] }))
		api.get.mockResolvedValueOnce(convo("c1", { messages: [answer("streaming")] }))
		await chat.reload()
		expect(chat.messages[0].status).toBe("done")
		expect(chat.messages[0].content).toBe("In transit.")
	})

	it("doesn't send while a chat is opening, and New Chat ends the loading", async () => {
		api.get.mockReturnValue(new Promise(() => {}))
		void chat.open("c9")
		expect(await chat.send("Hi", {})).toBe(false)
		expect(api.post).not.toHaveBeenCalled()
		chat.newChat()
		expect(chat.loading).toBe(false)
	})
})

describe("review fixes, round 2", () => {
	const streaming = {
		name: "a1",
		role: "assistant" as const,
		status: "streaming" as const,
		content: "",
		parts: [],
		error_code: null,
		model: "m1",
		time: "",
		tool_calls: 0,
	}

	it("a retry after a lost answer sends exactly the first request, even after moving page or model", async () => {
		api.post.mockRejectedValueOnce(new Error("Failed to fetch"))
		await chat.send("Where is L-00042?", { route: "loads" })
		chat.model = "m2"
		api.post.mockResolvedValueOnce({ ok: true, conversation: "c1", message: "a1" })
		api.get.mockResolvedValue({ items: [] })
		await chat.send("Where is L-00042?", { route: "carriers" })
		expect(api.post.mock.calls[1][1]).toEqual(api.post.mock.calls[0][1])
	})

	it("checks a live chat now and then, and a finish found that way refreshes tokens and Recent", async () => {
		vi.useFakeTimers()
		try {
			chat.stopPolling() // a timer an earlier test started is module state
			chat.show(convo("c1", { messages: [streaming] }))
			api.get.mockImplementation(async (method: string) =>
				method === "vecto.api.chat.conversation"
					? convo("c1", { messages: [{ ...streaming, status: "failed", error_code: "FAILED" }] })
					: method === "vecto.api.chat.status"
						? { ...READY, tokens_today: 900 }
						: { items: [] },
			)
			await vi.advanceTimersByTimeAsync(4000 * 7)
			expect(api.get).not.toHaveBeenCalled() // realtime is live: no read every 4 s
			await vi.advanceTimersByTimeAsync(4000)
			await vi.runOnlyPendingTimersAsync()
			expect(chat.messages[0].status).toBe("failed")
			expect(api.get).toHaveBeenCalledWith("vecto.api.chat.status")
			expect(chat.status?.tokens_today).toBe(900)
		} finally {
			vi.useRealTimers()
		}
	})
})

describe("review fixes, round 3", () => {
	const streaming = (text: string) => ({
		name: "a1",
		role: "assistant" as const,
		status: "streaming" as const,
		content: text,
		parts: text ? [{ type: "text" as const, text }] : [],
		error_code: null,
		model: "m1",
		time: "",
		tool_calls: 0,
	})

	it("a live check keeps the text streamed since the answer's last save", async () => {
		chat.stopPolling()
		chat.show(convo("c1", { messages: [streaming("In transit, ETA 14:00.")] }))
		api.get.mockResolvedValueOnce(convo("c1", { messages: [streaming("In tra")] }))
		await chat.reload()
		expect(chat.messages[0].content).toBe("In transit, ETA 14:00.")
		chat.stopPolling()
	})

	it("a confirmed card says Done even when the message was replaced while confirming", async () => {
		const card = {
			type: "preview" as const,
			tool: "vecto_tender_create",
			method: "vecto.api.tender.create",
			label: "Tender Load",
			args: { idempotency_key: "k1" },
			preview: { changes: [], notifications: [] },
			outcome: null,
		}
		chat.show(convo("c1", { messages: [{ ...streaming(""), status: "done", parts: [card] }] }))
		let commit!: (v: unknown) => void
		api.post.mockReturnValueOnce(new Promise((r) => (commit = r))).mockResolvedValue({ ok: true })
		const confirming = chat.confirmCard(chat.messages[0], 0)
		// The realtime "done" (or a read) replaces the message while the commit is on its way.
		chat.messages.splice(0, 1, { ...chat.messages[0], parts: [{ ...card }] })
		commit({ ok: true })
		await confirming
		expect((chat.messages[0].parts[0] as { outcome: string | null }).outcome).toBe("confirmed")
	})
})

describe("review fixes, round 4", () => {
	const msg = (name: string, status: "streaming" | "done", parts: unknown[] = []) => ({
		name,
		role: "assistant" as const,
		status,
		content: "",
		parts: parts as never,
		error_code: null,
		model: "m1",
		time: "",
		tool_calls: 0,
	})
	const card = {
		type: "preview" as const,
		tool: "t",
		method: "vecto.api.x.y",
		label: "Do It",
		args: { idempotency_key: "k1" },
		preview: { changes: [], notifications: [] },
		outcome: null,
	}

	it("a read that started before the next question doesn't drop it", async () => {
		chat.show(convo("c1", { messages: [msg("a1", "streaming")] }))
		let read!: (v: unknown) => void
		api.get.mockReturnValueOnce(new Promise((r) => (read = r)))
		const reading = chat.reload()
		socket.listener!({ conversation: "c1", message: "a1", type: "done", status: "done", parts: [] })
		api.post.mockResolvedValueOnce({ ok: true, conversation: "c1", message: "a2" })
		api.get.mockResolvedValue({ items: [] })
		await chat.send("And now?", {})
		read(convo("c1", { messages: [msg("a1", "streaming")] }))
		await reading
		expect(chat.messages.map((m) => m.name)).toContain("a2")
		chat.stopPolling()
	})

	it("a card settled here stays settled when a late read or 'done' brings it back pending", async () => {
		chat.show(convo("c1", { messages: [msg("a1", "done", [structuredClone(card)])] }))
		api.post.mockResolvedValue({ ok: true })
		await chat.cancelCard(chat.messages[0], 0)
		chat.show(convo("c1", { messages: [msg("a1", "done", [structuredClone(card)])] }))
		expect((chat.messages[0].parts[0] as typeof card).outcome).toBe("cancelled")
	})

	it("a background read keeps the model the person picked for the next question", async () => {
		chat.show(convo("c1", { model: "m1", messages: [msg("a1", "streaming")] }), true)
		chat.model = "m2"
		api.get.mockResolvedValueOnce(convo("c1", { model: "m1", messages: [msg("a1", "done")] }))
		await chat.reload()
		expect(chat.model).toBe("m2")
	})
})

describe("review fixes, round 5", () => {
	const card = {
		type: "preview" as const,
		tool: "t",
		method: "vecto.api.x.y",
		label: "Do It",
		args: { idempotency_key: "k1" },
		preview: { changes: [], notifications: [] },
		outcome: null,
	}
	const answer = (parts: unknown[], status: "streaming" | "done" = "streaming") => ({
		name: "a1",
		role: "assistant" as const,
		status,
		content: "",
		parts: parts as never,
		error_code: null,
		model: "m1",
		time: "",
		tool_calls: 0,
	})

	it("a card cancelled in another window takes the server's outcome", async () => {
		chat.show(convo("c1", { messages: [answer([structuredClone(card)], "done")] }))
		api.post.mockRejectedValueOnce(
			new ApiError([{ code: "NO_CHANGE", message: "This preview was already cancelled.", hint: null }], {
				ok: false,
				outcome: "cancelled",
			}),
		)
		await chat.confirmCard(chat.messages[0], 0)
		expect(chat.card("a1", 0).error).toBe("This preview was already cancelled.")
		expect((chat.messages[0].parts[0] as typeof card).outcome).toBe("cancelled")
	})

	it("after a missed event, a card waits for the answer as saved instead of landing in the wrong place", async () => {
		chat.stopPolling()
		chat.show(convo("c1", { messages: [answer([{ type: "text", text: "Checking." }])] }))
		const saved = [
			{ type: "text", text: "Checking." },
			{ type: "step", tool: "a", ok: true, code: null },
			card,
		]
		api.get.mockResolvedValueOnce(convo("c1", { messages: [answer(saved)] }))
		socket.listener!({ conversation: "c1", message: "a1", type: "part", index: 2, part: card })
		await new Promise((r) => setTimeout(r, 0))
		expect(chat.messages[0].parts.map((p) => p.type)).toEqual(["text", "step", "preview"])
		chat.stopPolling()
	})
})

describe("review fixes, round 6", () => {
	it("after a chat fails to open, a question isn't sent to the chat shown before it", async () => {
		chat.show(convo("c1"))
		api.get.mockRejectedValueOnce(new Error("Failed to fetch"))
		await chat.open("c9")
		expect(await chat.send("Hi", {})).toBe(false)
		expect(api.post).not.toHaveBeenCalled()
		chat.newChat()
		api.post.mockResolvedValueOnce({ ok: true, conversation: "c2", message: "a2" })
		api.get.mockResolvedValue({ items: [] })
		expect(await chat.send("Hi", {})).toBe(true)
		chat.stopPolling()
	})
})

describe("review fixes, round 7", () => {
	const card = () => ({
		type: "preview" as const,
		tool: "t",
		method: "vecto.api.x.y",
		label: "Do It",
		args: { idempotency_key: "k1" },
		preview: { changes: [], notifications: [] },
		outcome: null,
	})
	const done = (parts: unknown[]) => ({
		name: "a1",
		role: "assistant" as const,
		status: "done" as const,
		content: "",
		parts: parts as never,
		error_code: null,
		model: "m1",
		time: "",
		tool_calls: 0,
	})

	it("an answer without ok isn't taken as a done change", async () => {
		chat.show(convo("c1", { messages: [done([card()])] }))
		api.post.mockResolvedValueOnce({})
		await chat.confirmCard(chat.messages[0], 0)
		expect(chat.card("a1", 0).uncertain).toBe(true)
		expect((chat.messages[0].parts[0] as { outcome: string | null }).outcome).toBeNull()
	})

	it("a cancel refused because the change was committed shows the card confirmed", async () => {
		chat.show(convo("c1", { messages: [done([card()])] }))
		api.post.mockRejectedValueOnce(
			new ApiError([{ code: "NO_CHANGE", message: "This preview was already confirmed.", hint: null }], {
				ok: false,
				outcome: "confirmed",
			}),
		)
		await chat.cancelCard(chat.messages[0], 0)
		expect((chat.messages[0].parts[0] as { outcome: string | null }).outcome).toBe("confirmed")
	})
})

describe("reconnecting", () => {
	it("after a reconnect, the answer as saved replaces what this tab streamed", async () => {
		chat.stopPolling()
		const streaming = (text: string) => ({
			name: "a1",
			role: "assistant" as const,
			status: "streaming" as const,
			content: text,
			parts: [{ type: "text" as const, text }],
			error_code: null,
			model: "m1",
			time: "",
			tool_calls: 0,
		})
		chat.show(convo("c1", { messages: [streaming("Checking")] }))
		api.get.mockResolvedValueOnce(convo("c1", { messages: [streaming("Checking carriers. Two match.")] }))
		socket.connected!()
		await new Promise((r) => setTimeout(r, 0))
		expect(chat.messages[0].content).toBe("Checking carriers. Two match.")
		chat.stopPolling()
	})
})

describe("review fixes, round 8", () => {
	it("a read that started before an answer finished doesn't bring it back as streaming", () => {
		const m = (status: "streaming" | "done", content: string) => ({
			name: "a1",
			role: "assistant" as const,
			status,
			content,
			parts: [{ type: "text" as const, text: content }],
			error_code: null,
			model: "m1",
			time: "",
			tool_calls: 0,
		})
		const kept = reconcile([m("done", "All done.")], [m("streaming", "All")], true, ["a1"])
		expect(kept[0]).toMatchObject({ status: "done", content: "All done." })
	})
})

describe("review fixes, round 9", () => {
	it("an unclear answer to a question keeps its key, so sending again replays it", async () => {
		chat.status = { ready: true, models: [], default: "m1" } as never
		api.post.mockResolvedValueOnce(undefined)
		expect(await chat.send("Late loads?", {})).toBe(false)
		const first = (api.post.mock.calls[0][1] as { idempotency_key: string }).idempotency_key
		api.post.mockResolvedValueOnce({ ok: true, conversation: "c2", message: "a2" })
		api.get.mockResolvedValue({ items: [] })
		expect(await chat.send("Late loads?", {})).toBe(true)
		expect((api.post.mock.calls[1][1] as { idempotency_key: string }).idempotency_key).toBe(first)
		chat.stopPolling()
	})

	it("a chat opened before status loads keeps its own model", () => {
		chat.status = null
		chat.model = "own:anthropic:claude-fable-5-2"
		chat.show(convo("c1", { model: "m1" }), true)
		expect(chat.model).toBe("m1")
	})

	it("opening a chat whose model is gone starts on the default, not the model picked before", () => {
		const own = "own:anthropic:claude-fable-5-2"
		chat.status = { ready: true, models: [{ name: "m1" }, { name: own }], default: "m1" } as never
		chat.model = own // picked for another chat: the person's own key
		chat.show(convo("c1", { model: "gone" }), true)
		expect(chat.model).toBe("m1")
	})

	it("the answer shows the model the question was sent with, not one picked since", async () => {
		chat.status = { ready: true, models: [{ name: "m1" }, { name: "m2" }], default: "m1" } as never
		let answer!: (v: unknown) => void
		api.post.mockReturnValueOnce(new Promise((r) => (answer = r)))
		const sent = chat.send("Late loads?", {})
		chat.model = "m2"
		answer({ ok: true, conversation: "c2", message: "a2" })
		api.get.mockResolvedValue({ items: [] })
		await sent
		expect(chat.messages.find((m) => m.name === "a2")?.model).toBe("m1")
		chat.stopPolling()
	})
})

describe("review fixes, round 11", () => {
	it("an earlier answer finishing doesn't end the watch for the one just sent", async () => {
		chat.stopPolling()
		chat.show(convo("c1"))
		const answered = vi.spyOn(chat, "answered")
		const watch = vi.spyOn(chat, "watchAnswer").mockImplementation(() => {})
		chat.early = [{ conversation: "c1", message: "a0", type: "done", status: "done" }] as never
		await chat.afterSend("c1", "a2", "Next?")
		expect(answered).not.toHaveBeenCalled()
		expect(watch).toHaveBeenCalled()
		chat.stopPolling()
	})
})

describe("review fixes, round 12", () => {
	it("a send that fails after the person started a new chat says nothing there", async () => {
		chat.status = { ready: true, models: [], default: "m1" } as never
		let fail!: (e: unknown) => void
		api.post.mockReturnValueOnce(new Promise((_r, f) => (fail = f)))
		const sent = chat.send("Late loads?", {})
		chat.newChat()
		fail(new Error("Failed to fetch"))
		expect(await sent).toBe(false)
		expect(chat.sendError).toBeNull()
	})
})

describe("review fixes, round 13", () => {
	it("a late 'done' of an earlier answer doesn't stop the watch for the one being written", () => {
		chat.show(
			convo("c1", {
				messages: [
					{
						name: "a1",
						role: "assistant",
						status: "done",
						content: "",
						parts: [],
						error_code: null,
						model: "m1",
						time: "",
						tool_calls: 0,
					},
					{
						name: "a2",
						role: "assistant",
						status: "streaming",
						content: "",
						parts: [],
						error_code: null,
						model: "m1",
						time: "",
						tool_calls: 0,
					},
				] as never,
			}),
		)
		const stop = vi.spyOn(chat, "stopPolling")
		socket.listener!({ conversation: "c1", message: "a1", type: "done", status: "done" })
		expect(stop).not.toHaveBeenCalled()
		chat.stopPolling()
	})
})
