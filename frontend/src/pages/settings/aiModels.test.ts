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
vi.mock("@/api", async (orig) => ({
	...(await orig<typeof import("@/api")>()),
	get: (...a: unknown[]) => get(...a),
	post: vi.fn(),
}))
vi.mock("@/realtime", () => ({ useLive: () => {} }))
vi.mock("@/stores/chat", () => ({ useChat: () => ({ loadStatus: vi.fn() }) }))

import SettingsAiModels from "./SettingsAiModels.vue"
import PersonalKeysSection from "@/components/settings/PersonalKeysSection.vue"
import { ApiError } from "@/api"
import type { AiModelsData } from "@/modules/aiModels"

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

const DATA: AiModelsData = {
	providers: [
		{
			kind: "anthropic",
			label: "Anthropic",
			api: "Anthropic API",
			provider: "anthropic",
			state: "connected",
			key_set: true,
			key_last4: "a91c",
			base_url: "",
			active_models: 1,
			models: 1,
		},
	],
	models: [
		{
			name: "Claude Sonnet 5.5",
			title: "Claude Sonnet 5.5",
			flow_title: "Claude Sonnet 5.5",
			provider: "anthropic",
			provider_label: "Anthropic",
			kind: "anthropic",
			model_id: "claude-sonnet-5-5",
			tag: "Balanced",
			note: "",
			roles: [],
			default_for: [],
			enabled: true,
			reads_files: false,
			sort_order: 10,
			ready: true,
			version: "v1",
		},
	],
	defaults: {
		chat_model: null,
		chat_on_failure: "Show the Problem",
		chat_let_choose: 1,
		chat_max_tool_calls: 10,
		chat_daily_tokens: 200000,
	},
	on_failure_options: ["Show the Problem", "Try the Next Model"],
	roles: ["TMS Admin", "Dispatcher"],
	chat_on: false,
	personal: {
		on: false,
		roles: [],
		on_failure: "Show the Problem",
		on_failure_options: ["Show the Problem", "Use the Company Default"],
		people: 0,
	},
	modified: "2026-12-31 10:00:00",
}

const mountPage = () =>
	mount(SettingsAiModels, {
		global: {
			stubs: {
				SettingsFrame: Frame,
				WritePreviewDialog: Dialog,
				ConnectProviderDialog: true,
				ToneBadge: { props: ["label"], template: "<span>{{ label }}</span>" },
			},
		},
	})

describe("Settings · AI Models (board 125)", () => {
	beforeEach(() => {
		setActivePinia(createPinia())
		get.mockReset()
	})

	it("shows a loading state, then an error with retry", async () => {
		get.mockRejectedValueOnce(new ApiError([{ code: "FAILED", message: "down" }]))
		const w = mountPage()
		await w.vm.$nextTick()
		expect(w.find('[aria-busy="true"]').exists()).toBe(true)
		await flushPromises()
		expect(w.text()).toContain("down")
	})

	it("shows each provider's key only by its last four, and the models people can choose", async () => {
		get.mockResolvedValueOnce(DATA)
		const w = mountPage()
		await flushPromises()
		expect(w.text()).toContain("Key ••••••••a91c")
		expect(w.text()).toContain("TMS Admins Only")
		expect(w.text()).toContain("claude-sonnet-5-5")
	})

	it("a refresh keeps only the defaults being edited and takes the rest as saved", async () => {
		get.mockResolvedValueOnce(DATA)
		const w = mountPage()
		await flushPromises()
		const vm = (w.vm.$ as unknown as { setupState: unknown }).setupState as {
			defaults: AiModelsData["defaults"]
			load: () => Promise<void>
		}
		vm.defaults.chat_max_tool_calls = 20 // being edited
		get.mockResolvedValueOnce({
			...DATA,
			defaults: { ...DATA.defaults, chat_model: "Claude Sonnet 5.5" }, // a Connect elsewhere picked another
		})
		await vm.load()
		expect(vm.defaults.chat_model).toBe("Claude Sonnet 5.5")
		expect(Number(vm.defaults.chat_max_tool_calls)).toBe(20)
	})

	it("saving something else keeps the model being edited as typed", async () => {
		get.mockResolvedValue(DATA)
		const w = mountPage()
		await flushPromises()
		const vm = (w.vm.$ as unknown as { setupState: unknown }).setupState as {
			edit: (m: AiModelsData["models"][number]) => void
			draft: { note: string }
			onSaved: (model?: boolean) => Promise<void>
		}
		vm.edit(DATA.models[0])
		vm.draft.note = "Typed, not saved"
		await vm.onSaved() // the chat defaults were saved
		expect(vm.draft.note).toBe("Typed, not saved")
		await vm.onSaved(true) // the model itself was saved: its form starts again from what's saved
		expect(vm.draft.note).not.toBe("Typed, not saved")
	})

	it("Personal Keys: a refresh takes what's saved but keeps a change not yet saved", async () => {
		const w = mount(PersonalKeysSection, {
			props: { personal: DATA.personal, roles: DATA.roles, modified: DATA.modified },
			global: { stubs: { WritePreviewDialog: Dialog } },
		})
		const vm = (w.vm.$ as unknown as { setupState: unknown }).setupState as {
			draft: { on: boolean; roles: string[] }
			changed: Record<string, unknown>
		}
		vm.draft.on = true // being edited
		await w.setProps({ personal: { ...DATA.personal, roles: ["Dispatcher"] } }) // another admin saved roles
		expect(vm.draft.on).toBe(true)
		expect(vm.draft.roles).toEqual(["Dispatcher"])
		expect(vm.changed).toEqual({ on: 1 })
	})

	it("saves only what changed on a model, after a preview", async () => {
		get.mockResolvedValue(DATA)
		const w = mountPage()
		await flushPromises()
		await w.find("tbody tr").trigger("click")
		const form = w.find('[data-part="vecto.settings.ai_models.form"]')
		expect(form.exists()).toBe(true)
		const save = form.findAll("button").find((b) => b.text() === "Save Model")!
		expect(save.attributes("disabled")).toBeDefined() // nothing changed yet
		const chip = form.findAll("button").find((b) => b.text() === "Dispatcher")!
		await chip.trigger("click")
		expect(chip.attributes("aria-pressed")).toBe("true")
		await save.trigger("click")
		const dialog = w.find('[data-method="vecto.api.ai_models.save_model"]')
		expect(JSON.parse(dialog.attributes("data-args")!)).toEqual({
			name: "Claude Sonnet 5.5",
			values: { roles: ["Dispatcher"] },
			version: "v1",
		})
	})
})
