// @vitest-environment happy-dom
/* eslint-disable vue/one-component-per-file -- the test's stand-in components */
import { beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { defineComponent, h } from "vue"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const pass = (tag: string) =>
		dc({
			setup:
				(_p, { slots }) =>
				() =>
					h(tag, slots.default?.()),
		})
	return {
		Button: dc({
			props: { label: String, disabled: Boolean },
			emits: ["click"],
			setup:
				(p, { emit }) =>
				() =>
					h("button", { disabled: p.disabled, onClick: () => emit("click") }, p.label),
		}),
		Dropdown: pass("div"),
		Select: dc({ props: { modelValue: [String, Number] }, setup: () => () => h("select") }),
		Switch: dc({ props: { modelValue: Boolean }, setup: () => () => h("input", { type: "checkbox" }) }),
		TextInput: dc({
			props: { modelValue: { type: [String, Number], default: "" } },
			emits: ["update:modelValue"],
			setup:
				(p, { emit }) =>
				() =>
					h("input", {
						value: p.modelValue,
						onInput: (e: Event) => emit("update:modelValue", (e.target as HTMLInputElement).value),
					}),
		}),
		toast: { success: vi.fn(), error: vi.fn() },
	}
})

const get = vi.fn()
const post = vi.fn()
vi.mock("@/api", async (orig) => ({
	...(await orig<typeof import("@/api")>()),
	get: (...a: unknown[]) => get(...a),
	post: (...a: unknown[]) => post(...a),
}))
vi.mock("@/realtime", () => ({ useLive: () => {} }))
vi.mock("@/stores/chat", () => ({ useChat: () => ({ loadStatus: vi.fn() }) }))

import SettingsMyAiModels from "./SettingsMyAiModels.vue"
import { ApiError } from "@/api"
import type { MyAiModels } from "@/modules/aiKeys"

// Stand-ins for the frame and the save dialog.
const Frame = defineComponent({
	setup:
		(_p, { slots }) =>
		() =>
			h("div", [slots.actions?.(), slots.default?.(), slots.side?.()]),
})
// Captures the save dialog's arguments instead of opening it.
const Dialog = defineComponent({
	props: {
		method: { type: String, default: "" },
		args: { type: Object, default: () => ({}) },
		open: Boolean,
	},
	setup: (p) => () =>
		h("div", { "data-test": "dialog", "data-method": p.method, "data-args": JSON.stringify(p.args) }),
})

const DATA: MyAiModels = {
	can_add: true,
	kinds: [
		{ kind: "anthropic", label: "Anthropic" },
		{ kind: "openai", label: "OpenAI" },
	],
	keys: [
		{
			kind: "anthropic",
			label: "Anthropic",
			last_four: "c210",
			last_tested: null,
			added: "2026-12-02 10:00:00",
			models: [
				{ model_id: "claude-fable-5-2", title: "Claude Fable 5.2", enabled: true, company: false },
				{ model_id: "claude-sonnet-5-5", title: "Claude Sonnet 5.5", enabled: false, company: true },
			],
		},
	],
	company_models: [
		{ name: "Claude Sonnet 5.5", title: "Claude Sonnet 5.5", provider: "Anthropic", tag: "Balanced" },
	],
	unavailable: [{ title: "Claude Opus 5.5", roles: ["TMS Admin"] }],
	choices: [
		{ name: "Claude Sonnet 5.5", title: "Claude Sonnet 5.5", provider: "Anthropic" },
		{ name: "own:anthropic:claude-fable-5-2", title: "Claude Fable 5.2", provider: "Anthropic", own: true },
	],
	defaults: {
		default_model: null,
		role_default: "Claude Sonnet 5.5",
		choose: true,
		on_failure: "Show the Problem",
	},
}

const mountPage = () =>
	mount(SettingsMyAiModels, {
		global: {
			stubs: {
				SettingsFrame: Frame,
				WritePreviewDialog: Dialog,
				ToneBadge: { props: ["label"], template: "<span>{{ label }}</span>" },
			},
		},
	})

describe("Settings · My AI Models (board 132)", () => {
	beforeEach(() => {
		setActivePinia(createPinia())
		get.mockReset()
		post.mockReset()
	})

	it("shows a loading state, then an error with retry", async () => {
		get.mockRejectedValueOnce(new ApiError([{ code: "FAILED", message: "down" }]))
		const w = mountPage()
		await w.vm.$nextTick()
		expect(w.find('[aria-busy="true"]').exists()).toBe(true)
		await flushPromises()
		expect(w.text()).toContain("down")
	})

	it("shows the company's models, and the person's key only by its last four", async () => {
		get.mockResolvedValueOnce(DATA)
		const w = mountPage()
		await flushPromises()
		expect(w.text()).toContain("Claude Sonnet 5.5")
		expect(w.text()).toContain("••••••••c210")
		expect(w.text()).toContain("One more company model needs the TMS Admin role.")
		expect(w.text()).toContain("Hidden: your company already gives you this one")
	})

	it("names the role's default when nothing is picked", async () => {
		get.mockResolvedValueOnce(DATA)
		const w = mountPage()
		await flushPromises()
		const vm = (w.vm.$ as unknown as { setupState: unknown }).setupState as {
			startOptions: { label: string; value: string }[]
			startWith: string | null
		}
		expect(vm.startWith).toBe(null)
		expect(vm.startOptions[0].label).toBe("My Role's Default (Claude Sonnet 5.5)")
	})

	it("can't change Start New Chats With while choosing is off", async () => {
		get.mockResolvedValueOnce({ ...DATA, defaults: { ...DATA.defaults, choose: false } })
		const w = mountPage()
		await flushPromises()
		expect(w.text()).toContain("your admin turned off choosing a model")
	})

	it("says when personal keys aren't on for the role, and offers no Add Key", async () => {
		get.mockResolvedValueOnce({ ...DATA, can_add: false, keys: [] })
		const w = mountPage()
		await flushPromises()
		expect(w.text()).toContain("Personal keys aren't on for your role")
		expect(w.find('[data-part="vecto.settings.my_ai_models.add"]').exists()).toBe(false)
	})

	it("a refresh keeps the switches being changed", async () => {
		get.mockResolvedValue(DATA)
		const w = mountPage()
		await flushPromises()
		const vm = (w.vm.$ as unknown as { setupState: unknown }).setupState as {
			toggle: (k: unknown, m: unknown, on: boolean) => void
			load: () => Promise<void>
			dirtyKinds: string[]
		}
		vm.toggle(DATA.keys[0], DATA.keys[0].models[1], true)
		await vm.load()
		expect(vm.dirtyKinds).toEqual(["anthropic"])
	})

	it("a saved key's switches show what's stored, though the dialog closed first", async () => {
		get.mockResolvedValue(DATA)
		const w = mountPage()
		await flushPromises()
		const vm = (w.vm.$ as unknown as { setupState: unknown }).setupState as {
			toggle: (k: unknown, m: unknown, on: boolean) => void
			writing: unknown
			committed: unknown
			onSaved: () => Promise<void>
			toggles: Record<string, unknown>
		}
		vm.toggle(DATA.keys[0], DATA.keys[0].models[1], true)
		vm.writing = { kind: "models", key: DATA.keys[0] }
		vm.committed = vm.writing // Confirm
		vm.writing = null // the dialog closed before saying it's done
		await vm.onSaved()
		expect(vm.toggles).toEqual({})
	})

	it("with no role default, the first option names my model that answers, on my key", async () => {
		get.mockResolvedValue({
			...DATA,
			defaults: { ...DATA.defaults, role_default: null, fallback: "own:anthropic:claude-fable-5-2" },
		})
		const w = mountPage()
		await flushPromises()
		const vm = (w.vm.$ as unknown as { setupState: unknown }).setupState as {
			startOptions: { label: string }[]
		}
		expect(vm.startOptions[0].label).toBe("First of My Models (Claude Fable 5.2 · your key)")
	})

	it("two of a key's models with one title show their Model IDs", async () => {
		const twins = [
			{ model_id: "gpt-x-01", title: "GPT X", enabled: true, company: false },
			{ model_id: "gpt-x-06", title: "GPT X", enabled: false, company: false },
		]
		get.mockResolvedValue({ ...DATA, keys: [{ ...DATA.keys[0], models: twins }] })
		const w = mountPage()
		await flushPromises()
		expect(w.text()).toContain("GPT X (gpt-x-01)")
		expect(w.text()).toContain("GPT X (gpt-x-06)")
	})

	it("switching the provider clears the key typed for the other one", async () => {
		get.mockResolvedValue(DATA)
		const w = mountPage()
		await flushPromises()
		const vm = (w.vm.$ as unknown as { setupState: unknown }).setupState as {
			newKey: string
			listed: unknown[]
			kindChanged: () => void
		}
		vm.newKey = "sk-ant-typed"
		vm.listed = [{ model_id: "m", title: "M", company: false }]
		vm.kindChanged()
		expect([vm.newKey, vm.listed]).toEqual(["", []])
	})

	it("drops a key test's answer when the key changed while it was tested", async () => {
		get.mockResolvedValue(DATA)
		const w = mountPage()
		await flushPromises()
		const vm = (w.vm.$ as unknown as { setupState: unknown }).setupState as {
			newKey: string
			listed: unknown[]
			testNew: () => Promise<void>
		}
		let answer!: (v: unknown) => void
		post.mockReturnValueOnce(new Promise((r) => (answer = r)))
		vm.newKey = "sk-first"
		const tested = vm.testNew()
		vm.newKey = "sk-second"
		answer({ ok: true, models: [{ model_id: "m", title: "M", company: false }], errors: [] })
		await tested
		expect(vm.listed).toEqual([])
	})
})
