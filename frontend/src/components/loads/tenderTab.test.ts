// @vitest-environment happy-dom
// The tender dialog with the compliance gate (brief 0028, boards 140–145): a review found only at preview time.
import { describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const input = dc({
		inheritAttrs: false,
		props: { modelValue: [String, Number] },
		emits: ["update:modelValue"],
		setup:
			(p, { attrs, emit }) =>
			() =>
				h("textarea", {
					...attrs,
					value: p.modelValue ?? "",
					onInput: (e: Event) => emit("update:modelValue", (e.target as HTMLTextAreaElement).value),
				}),
	})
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
		Textarea: input,
		TextInput: input,
		Dropdown: dc({
			setup:
				(_p, { slots }) =>
				() =>
					h("div", slots.default?.()),
		}),
		toast: { success: vi.fn() },
		Button: dc({
			props: { label: String, disabled: Boolean },
			emits: ["click"],
			setup:
				(p, { emit }) =>
				() =>
					h("button", { disabled: p.disabled, onClick: () => emit("click") }, p.label),
		}),
	}
})

const review = {
	code: "COMPLIANCE_REVIEW",
	message: "Lone Star Haulers needs a compliance review: FMCSA couldn't be checked: no answer.",
	hint: "A Carrier Manager or TMS Admin can tender anyway with an override reason.",
	reasons: [{ code: "REGISTRY_UNCHECKED", message: "FMCSA couldn't be checked: no answer." }],
}
const post = vi.fn()
vi.mock("@/api", async (orig) => {
	const real = await orig<typeof import("@/api")>()
	return {
		...real,
		get: vi.fn().mockResolvedValue([
			{
				carrier: "c-1",
				carrier_title: "Lone Star Haulers",
				status: "Active",
				compliance: "compliant", // the list said fine; the fresh check at preview time doesn't
				compliance_reasons: [],
				blocked_reason: null,
				has_equipment: true,
				lane_loads: 3,
				last_offer: 1900,
				margin: 400,
				margin_pct: 17.4,
			},
		]),
		post: (...a: unknown[]) => post(...a),
	}
})

import LoadTenderTab from "./LoadTenderTab.vue"
import { ApiError } from "@/api"
import { useSession } from "@/stores/session"
import type { LoadSummary } from "@/types"

const LOAD = {
	name: "id-1",
	load_number: "L-00042",
	status: "Quoting",
	currency: "USD",
	modified: "m1",
	can_tender: true,
	can_dispatch: false,
	total_sell: 2300,
	tenders: [],
} as unknown as LoadSummary

const button = (w: ReturnType<typeof mount>, label: string) =>
	w.findAll("button").find((b) => b.text() === label)!

describe("LoadTenderTab compliance gate", () => {
	it("keeps the override reason editable after Back when the review came from the preview", async () => {
		setActivePinia(createPinia())
		useSession().boot = { user: "u", full_name: "U", roles: ["Carrier Manager"] } as never
		post.mockImplementation(async (_m: string, args: Record<string, unknown>) => {
			if (!args.override_reason) throw new ApiError([review as never])
			return { ok: true, preview: { changes: [] }, compliance_check: null, warnings: [] }
		})
		const w = mount(LoadTenderTab, {
			props: { load: LOAD },
			global: { stubs: { RouterLink: true, LinkValue: true, ToneBadge: true } },
		})
		await flushPromises()
		await button(w, "Tender").trigger("click")
		await button(w, "Preview").trigger("click")
		await flushPromises()

		const notice = w.find('[data-part="vecto.load.tender.compliance"]')
		expect(notice.text()).toContain("FMCSA couldn't be checked: no answer.")
		const reason = () => w.find('textarea[placeholder="Why tender this carrier anyway?"]')
		await reason().setValue("FMCSA site down; authority checked by phone")
		await button(w, "Preview").trigger("click")
		await flushPromises()
		expect(post.mock.calls.at(-1)![1]).toMatchObject({
			override_reason: "FMCSA site down; authority checked by phone",
			dry_run: true,
		})

		await button(w, "Back").trigger("click")
		expect(reason().exists()).toBe(true)
		expect((reason().element as HTMLTextAreaElement).value).toBe(
			"FMCSA site down; authority checked by phone",
		)
	})
})
