// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"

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
	return {
		Dialog,
		Button: dc({
			inheritAttrs: false,
			props: { label: String, disabled: Boolean },
			emits: ["click"],
			setup:
				(p, { attrs, emit }) =>
				() =>
					h("button", { ...attrs, disabled: p.disabled, onClick: () => emit("click") }, p.label),
		}),
		toast: { success: vi.fn(), error: vi.fn() },
	}
})

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock("@/api", async (importOriginal) => ({ ...(await importOriginal<object>()), ...api }))

import { ApiError } from "@/api"
import ChatLimitBanner from "./ChatLimitBanner.vue"

describe("Ask for More (board 128)", () => {
	beforeEach(() => {
		setActivePinia(createPinia())
		api.post.mockReset()
	})

	it("shows who gets told before asking", async () => {
		api.post.mockResolvedValue({
			ok: true,
			dry_run: true,
			preview: { changes: [], notifications: ["2 TMS Admins get a notification: Demo used today's tokens"] },
			errors: [],
		})
		const w = mount(ChatLimitBanner)
		await w.find('[data-part="vecto.chat.limit.ask"]').trigger("click")
		await flushPromises()
		expect(w.find('[data-part="vecto.chat.limit.ask.preview"]').text()).toContain(
			"2 TMS Admins get a notification",
		)
		w.unmount()
	})

	it("says Asked when the preview finds an earlier request today", async () => {
		api.post.mockRejectedValue(
			new ApiError([{ code: "NO_CHANGE", message: "You already asked today.", hint: "" }], { ok: false }),
		)
		const w = mount(ChatLimitBanner)
		await w.find('[data-part="vecto.chat.limit.ask"]').trigger("click")
		await flushPromises()
		const ask = w.find('[data-part="vecto.chat.limit.ask"]')
		expect(ask.text()).toBe("Asked")
		expect(ask.attributes("disabled")).toBeDefined()
		expect(w.find('[role="dialog"]').exists()).toBe(false)
		w.unmount()
	})
})
