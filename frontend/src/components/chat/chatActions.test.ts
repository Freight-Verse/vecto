// @vitest-environment happy-dom
// The composer's suggested actions menu (brief 0051, board 122).
import { beforeEach, describe, expect, it, vi } from "vitest"
import { mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import type { FilledAction } from "@/aiActions"
import type { ChatStatus } from "@/chat"

// Frappe UI's source doesn't load under Vitest: the menu renders its groups and items as buttons.
vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	type Item = { label: string; onClick?: () => void }
	return {
		Button: dc({
			inheritAttrs: false,
			props: { label: String, disabled: Boolean, loading: Boolean },
			setup:
				(p, { attrs, slots }) =>
				() =>
					h("button", { ...attrs, disabled: p.disabled || p.loading }, [slots.prefix?.(), p.label]),
		}),
		Textarea: dc({
			inheritAttrs: false,
			props: { modelValue: String },
			emits: ["update:modelValue"],
			setup:
				(p, { attrs, emit }) =>
				() =>
					h("textarea", {
						...attrs,
						value: p.modelValue ?? "",
						onInput: (e: Event) => emit("update:modelValue", (e.target as HTMLTextAreaElement).value),
					}),
		}),
		Dropdown: dc({
			props: { options: Array },
			setup:
				(p, { slots, attrs }) =>
				() =>
					h("div", attrs, [
						slots.default?.(),
						...((p.options ?? []) as { group: string; options: Item[] }[]).map((g) =>
							h("section", { "data-group": g.group }, [
								...g.options.map((o) =>
									h("button", { "data-item": o.label, onClick: () => o.onClick?.() }, [
										slots["item-label"]?.({ item: o }) ?? o.label,
									]),
								),
							]),
						),
					]),
		}),
		Tooltip: dc({
			setup:
				(_p, { slots }) =>
				() =>
					h("div", slots.default?.()),
		}),
		toast: { success: vi.fn(), error: vi.fn() },
	}
})

import ChatInput from "./ChatInput.vue"
import { useChat } from "@/stores/chat"

const READY = {
	ready: true,
	reason: null,
	models: [],
	default: null,
	can_manage: false,
	max_tool_calls: 10,
	max_tokens: 8000,
	tokens_today: 0,
} as unknown as ChatStatus

const ACTIONS: FilledAction[] = [
	{ name: "a1", label: "Summarize", prompt: "", text: "Summarize Loads.", kind: "Ask", send: "Send" },
	{
		name: "a2",
		label: "Price a lane",
		prompt: "",
		text: "Price a load from …",
		kind: "Ask",
		send: "Fill In",
	},
	{ name: "a3", label: "Tender", prompt: "", text: "Tender L-1.", kind: "Change", send: "Send" },
]

function composer(canManage = false) {
	useChat().status = READY
	return mount(ChatInput, { props: { actions: ACTIONS, canManage } })
}

beforeEach(() => setActivePinia(createPinia()))

describe("the suggested actions menu", () => {
	it("lists Ask actions, then changes; Manage only for TMS Admins", () => {
		const w = composer()
		const groups = w.findAll("[data-group]").map((g) => g.attributes("data-group"))
		expect(groups).toEqual(["Ask", "Make a Change · Preview First"])
		expect(w.find('[data-group="Ask"]').text()).toContain("Fills In")
		expect(w.find('[data-item="Manage Suggested Actions"]').exists()).toBe(false)
		const admin = composer(true)
		admin.find('[data-item="Manage Suggested Actions"]').trigger("click")
		expect(admin.emitted("manage")).toHaveLength(1)
		// A page with no actions still offers Manage to a TMS Admin, to add its first.
		useChat().status = READY
		const empty = mount(ChatInput, { props: { actions: [], canManage: true } })
		expect(empty.find('[data-item="Manage Suggested Actions"]').exists()).toBe(true)
	})

	it("sends a Send action and keeps the draft; Fill In puts the question in the box", async () => {
		const w = composer()
		await w.find("textarea").setValue("my draft")
		await w.find('[data-item="Summarize"]').trigger("click")
		expect(w.emitted("send")).toEqual([["Summarize Loads.", []]]) // a suggested action goes without the box's files
		expect((w.find("textarea").element as HTMLTextAreaElement).value).toBe("my draft")
		await w.find('[data-item="Price a lane"]').trigger("click")
		expect((w.find("textarea").element as HTMLTextAreaElement).value).toBe("Price a load from …")
		expect(w.emitted("send")).toHaveLength(1)
	})

	it("doesn't send while the daily limit holds company questions", async () => {
		const w = composer()
		useChat().status = { ...READY, daily_limit: 100, company_tokens_today: 100 } as ChatStatus
		await w.find('[data-item="Summarize"]').trigger("click")
		expect(w.emitted("send")).toBeUndefined()
	})
})
