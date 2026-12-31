// Suggested actions for a page (brief 0051): reloads when the page, or the open load, changes.
import { beforeEach, describe, expect, it, vi } from "vitest"
import { effectScope, nextTick, ref } from "vue"

const get = vi.fn()
vi.mock("@/api", () => ({ get: (...a: unknown[]) => get(...a) }))
// The live subscription the composable asks for, and its refresh callback.
const live: { run: (() => void) | null; options: (() => unknown) | null } = { run: null, options: null }
vi.mock("@/realtime", () => ({
	useLive: (run: () => void, options: () => unknown) => {
		live.run = run
		live.options = options
		return {}
	},
}))

import { fillActions, takeDraft, useSuggestedActions, type ActionPage } from "./aiActions"

const flush = () => new Promise((r) => setTimeout(r, 0))
const action = (label: string) => ({ name: label, label, prompt: label, kind: "Ask", send: "Send" })

describe("useSuggestedActions", () => {
	beforeEach(() => {
		get.mockReset()
		live.run = null
		live.options = null
	})

	it("watches the open load its Only When actions depend on, and asks again when it changes", async () => {
		get.mockResolvedValueOnce({ actions: [action("Tender")], can_manage: false, load: "uuid-1" })
		const where = ref<ActionPage>({ page: "load", record: "L-00042", label: "L-00042" })
		const scope = effectScope()
		const out = scope.run(() => useSuggestedActions(where, ref(true)))!
		await flush()
		expect(out.actions.value.map((a) => a.label)).toEqual(["Tender"])
		expect(live.options?.()).toEqual({ doc: { doctype: "Load Order", name: "uuid-1" } })

		// The load moves from Planning to Covered: Tender goes, Dispatch comes.
		get.mockResolvedValueOnce({ actions: [action("Dispatch")], can_manage: false, load: "uuid-1" })
		live.run?.()
		await flush()
		expect(get).toHaveBeenLastCalledWith("vecto.api.ai_actions.for_page", { page: "load", record: "L-00042" })
		expect(out.actions.value.map((a) => a.label)).toEqual(["Dispatch"])

		// Another page: nothing to watch until its reply names a load.
		get.mockResolvedValueOnce({ actions: [], can_manage: false, load: null })
		where.value = { page: "loads", record: null, label: "Loads" }
		await nextTick()
		expect(live.options?.()).toBeNull()
		await flush()
		expect(live.options?.()).toBeNull()
		scope.stop()
	})

	it("fills {view} on a record page with the page name the server sends", async () => {
		const ask = { ...action("Summary"), prompt: "Summarize {view}." }
		get.mockResolvedValueOnce({ actions: [ask], can_manage: false, load: null, view: "Load Form" })
		const where = ref<ActionPage>({ page: "load", record: "L-00042", label: "L-00042" })
		const scope = effectScope()
		const out = scope.run(() => useSuggestedActions(where, ref(true)))!
		await flush()
		expect(fillActions(out.actions.value, where.value, out.view.value)[0].text).toBe("Summarize Load Form.")
		scope.stop()
	})

	it("asks once when a refresh rebuilds the page with the same page and record (Codex)", async () => {
		get.mockResolvedValue({ actions: [action("Tender")], can_manage: false, load: null })
		const where = ref<ActionPage>({ page: "load", record: "L-00042", label: "L-00042" })
		const scope = effectScope()
		scope.run(() => useSuggestedActions(where, ref(true)))
		await flush()
		where.value = { page: "load", record: "L-00042", label: "L-00042" } // a chat reload, same page
		await flush()
		expect(get).toHaveBeenCalledTimes(1)
		scope.stop()
	})
})

describe("takeDraft (Try in Chat)", () => {
	const box = (typed: string) => {
		let text = typed
		return { text: () => text, fill: vi.fn((v: string) => (text = v)) }
	}

	it("keeps a question already typed in the box, and says so", async () => {
		const chat = { composerDraft: "Summarize Loads List." as string | null, newChat: vi.fn() }
		const b = box("My long question")
		const warn = vi.fn()
		await takeDraft(chat, b, warn)
		expect(b.text()).toBe("My long question")
		expect(chat.newChat).not.toHaveBeenCalled()
		expect(warn).toHaveBeenCalled()
		expect(chat.composerDraft).toBeNull()
	})

	it("starts a new chat with the question in an empty box", async () => {
		const chat = { composerDraft: "Summarize Loads List." as string | null, newChat: vi.fn() }
		const b = box("")
		await takeDraft(chat, b, vi.fn())
		expect(chat.newChat).toHaveBeenCalled()
		expect(b.text()).toBe("Summarize Loads List.")
	})
})
