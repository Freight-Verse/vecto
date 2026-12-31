// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const Dialog = Object.assign(
		dc({
			props: { open: Boolean },
			setup:
				(p, { slots }) =>
				() =>
					p.open ? h("div", { role: "dialog" }, slots.default?.()) : null,
		}),
		{
			Title: dc({
				setup:
					(_p, { slots }) =>
					() =>
						h("h2", slots.default?.()),
			}),
		},
	)
	const Input = dc({
		props: { modelValue: { type: [String, Number], default: "" }, type: String, placeholder: String },
		emits: ["update:modelValue"],
		setup:
			(p, { emit }) =>
			() =>
				h("input", {
					type: p.type ?? "text",
					value: p.modelValue,
					placeholder: p.placeholder,
					onInput: (e: Event) => emit("update:modelValue", (e.target as HTMLInputElement).value),
				}),
	})
	return {
		Dialog,
		TextInput: Input,
		Select: dc({ props: { modelValue: String }, setup: () => () => h("select") }),
		Switch: dc({
			props: { modelValue: Boolean },
			emits: ["update:modelValue"],
			setup:
				(p, { emit, attrs }) =>
				() =>
					h("input", {
						type: "checkbox",
						checked: p.modelValue,
						"aria-label": attrs["aria-label"],
						onChange: (e: Event) => emit("update:modelValue", (e.target as HTMLInputElement).checked),
					}),
		}),
		Button: dc({
			props: { label: String, disabled: Boolean, loading: Boolean },
			emits: ["click"],
			setup:
				(p, { emit }) =>
				() =>
					h("button", { disabled: p.disabled, onClick: () => emit("click") }, p.label),
		}),
	}
})

const post = vi.fn()
vi.mock("@/api", async (orig) => ({
	...(await orig<typeof import("@/api")>()),
	post: (...a: unknown[]) => post(...a),
}))

import ConnectProviderDialog from "./ConnectProviderDialog.vue"

const FOUND = [
	{ model_id: "claude-opus-5-5", title: "Claude Opus 5.5", tag: "Best", tools: true, known: false },
	{ model_id: "claude-sonnet-5-5", title: "Claude Sonnet 5.5", tag: "Balanced", tools: true, known: false },
]

function button(w: ReturnType<typeof mount>, label: string) {
	const b = w.findAll("button").find((x) => x.text() === label)
	if (!b) throw new Error(`no ${label} button`)
	return b
}

describe("Connect a provider (boards 179, 183, 184)", () => {
	beforeEach(() => post.mockReset())

	it("tests the key, shows the problem, then the models found, and previews only after a fresh test", async () => {
		const w = mount(ConnectProviderDialog, { props: { open: true, kind: "anthropic" } })
		const key = w.find('input[type="password"]')
		expect(button(w, "Test Connection").attributes("disabled")).toBeDefined() // no key yet
		await key.setValue("sk-bad")
		post.mockResolvedValueOnce({
			ok: false,
			models: [],
			errors: [{ code: "AI_AUTH", message: "Anthropic refused the key.", hint: "Check the key." }],
		})
		await button(w, "Test Connection").trigger("click")
		await flushPromises()
		expect(post.mock.calls[0][0]).toBe("vecto.api.ai_models.test_provider")
		expect(post.mock.calls[0][1]).toMatchObject({ kind: "anthropic", api_key: "sk-bad" })
		expect(w.find('[data-part="vecto.settings.ai_models.problem"]').text()).toContain("refused the key")
		expect(button(w, "Preview").attributes("disabled")).toBeDefined()

		await key.setValue("sk-good")
		post.mockResolvedValueOnce({ ok: true, models: FOUND, errors: [] })
		await button(w, "Test Connection").trigger("click")
		await flushPromises()
		expect(w.text()).toContain("2 models found with this key.")
		expect(w.text()).toContain("2 models to turn on")
		expect(button(w, "Preview").attributes("disabled")).toBeUndefined()

		await key.setValue("sk-other") // changed after the test: test again before Connect
		expect(w.text()).toContain("Change the details and test again")
		expect(button(w, "Preview").attributes("disabled")).toBeDefined()
		await key.setValue("sk-good")

		await w.find('input[aria-label="Turn on Claude Opus 5.5"]').setValue(false)
		post.mockResolvedValueOnce({
			ok: true,
			dry_run: true,
			preview: { changes: [], notifications: ["Only TMS Admins can use the new models"] },
			destinations: ["fp-anthropic"],
		})
		await button(w, "Preview").trigger("click")
		await flushPromises()
		const [method, args] = post.mock.calls[2]
		expect(method).toBe("vecto.api.ai_models.connect")
		expect(args).toMatchObject({
			kind: "anthropic",
			api_key: "sk-good",
			dry_run: true,
			models: [{ model_id: "claude-sonnet-5-5", title: "Claude Sonnet 5.5", tag: "Balanced" }],
		})
		expect(w.text()).toContain("Only TMS Admins can use the new models")

		post.mockResolvedValueOnce({ ok: true, dry_run: false, preview: { changes: [] } })
		await button(w, "Connect Anthropic").trigger("click")
		await flushPromises()
		// Confirm agrees only to where the preview said chats go.
		expect(post.mock.calls[3][1]).toMatchObject({ dry_run: false, destinations: ["fp-anthropic"] })
	})

	it("asks an OpenAI-compatible server for its https Base URL and sends typed Model IDs", async () => {
		const w = mount(ConnectProviderDialog, { props: { open: true, kind: "openai_compatible" } })
		const [url, ids] = w.findAll('input[type="text"]')
		await url.setValue("http://llm.example.com/v1")
		expect(button(w, "Test Connection").attributes("disabled")).toBeDefined()
		await url.setValue("https://llm.example.com/v1")
		await ids.setValue("m1, m2")
		post.mockResolvedValueOnce({ ok: true, models: [], errors: [] })
		await button(w, "Test Connection").trigger("click")
		await flushPromises()
		expect(post.mock.calls[0][1]).toMatchObject({
			kind: "openai_compatible",
			base_url: "https://llm.example.com/v1",
			model_ids: ["m1", "m2"],
		})
		expect(post.mock.calls[0][1].api_key).toBeUndefined() // no key typed: none sent
	})
})
