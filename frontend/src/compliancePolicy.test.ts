// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest"
import { mount } from "@vue/test-utils"

// Stand-ins for Frappe UI: buttons, a segmented control that lists its options, a text input with v-model.
vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	return {
		Button: dc({
			props: { label: String, disabled: Boolean },
			emits: ["click"],
			setup:
				(p, { attrs, emit }) =>
				() =>
					h("button", { ...attrs, disabled: p.disabled, onClick: () => emit("click") }, p.label),
		}),
		TabButtons: dc({
			props: { modelValue: String, options: Array },
			emits: ["update:modelValue"],
			setup:
				(p, { attrs, emit }) =>
				() =>
					h(
						"div",
						{ ...attrs, role: "radiogroup" },
						(p.options as { value: string; label: string; disabled?: boolean }[]).map((o) =>
							h(
								"button",
								{
									"data-action": o.value,
									"aria-checked": String(o.value === p.modelValue),
									disabled: o.disabled,
									onClick: () => emit("update:modelValue", o.value),
								},
								o.label,
							),
						),
					),
		}),
		TextInput: dc({
			inheritAttrs: false,
			props: { modelValue: [String, Number] },
			emits: ["update:modelValue"],
			setup:
				(p, { attrs, emit }) =>
				() =>
					h("input", {
						...attrs,
						value: p.modelValue ?? "",
						onInput: (e: Event) => emit("update:modelValue", (e.target as HTMLInputElement).value),
					}),
		}),
		Dialog: Object.assign(
			dc({
				props: { open: Boolean },
				setup:
					(p, { slots }) =>
					() =>
						p.open ? h("div", slots.default?.()) : null,
			}),
			{
				Title: dc({
					setup:
						(_p, { slots }) =>
						() =>
							h("h2", slots.default?.()),
				}),
			},
		),
		toast: { success: vi.fn() },
	}
})

import PolicyEffect from "@/components/compliance/PolicyEffect.vue"
import PolicySection from "@/components/compliance/PolicySection.vue"
import {
	changeLabel,
	changeValue,
	footNote,
	moveNames,
	newlyBlocks,
	policyChanges,
	policyDraftOf,
	policySubtitle,
	type Policy,
	type PolicyRule,
} from "./compliancePolicy"

const rule = (extra: Partial<PolicyRule>): PolicyRule => ({
	rule: "X",
	label: "X",
	help: "",
	action: "Review",
	actions: ["Block", "Review", "Warn", "Off"],
	threshold: null,
	days: null,
	amount: null,
	needs_data: false,
	note: null,
	carriers: 0,
	...extra,
})
const POLICY: Policy = {
	name: "p1",
	region: "US",
	currency: "USD",
	modified: "2026-12-18 14:05:00",
	modified_by: "a@x",
	modified_by_title: "Anupam V.",
	is_default: true,
	fixed: [
		{ rule: "DO_NOT_USE", label: "Do Not Use", action: "Block" },
		{ rule: "OUT_OF_SERVICE", label: "Out of Service", action: "Block" },
		{ rule: "CARRIER_INACTIVE", label: "Carrier Inactive", action: "Review" },
	],
	fixed_carriers: 2,
	rules: [
		rule({
			rule: "INSURANCE_EXPIRED",
			label: "Insurance Expired",
			actions: ["Block", "Review"],
			carriers: 1,
		}),
		rule({
			rule: "INSURANCE_EXPIRING",
			label: "Insurance Expiring",
			action: "Warn",
			threshold: "days",
			days: 30,
			carriers: 14,
		}),
		rule({
			rule: "AUTO_LIABILITY_BELOW_MINIMUM",
			label: "Auto Liability Below Minimum",
			threshold: "amount",
			amount: 1000000,
		}),
		rule({ rule: "BOC3_MISSING", label: "No BOC-3 on File", action: "Off", needs_data: true }),
	],
	states: { compliant: 186, warning: 17, review: 7, blocked: 2 },
	carriers: 212,
	can_edit: true,
}

describe("the policy draft", () => {
	it("sends only what changed, one entry per rule", () => {
		const draft = policyDraftOf(POLICY)
		expect(policyChanges(POLICY, draft)).toEqual([])
		draft.INSURANCE_EXPIRING = { action: "Warn", limit: "45" }
		draft.AUTO_LIABILITY_BELOW_MINIMUM = { action: "Block", limit: "" }
		expect(policyChanges(POLICY, draft)).toEqual([
			{ rule: "INSURANCE_EXPIRING", days: 45 },
			{ rule: "AUTO_LIABILITY_BELOW_MINIMUM", action: "Block", amount: null },
		])
		expect(newlyBlocks(POLICY, draft, "AUTO_LIABILITY_BELOW_MINIMUM")).toBe(true)
		expect(newlyBlocks(POLICY, draft, "INSURANCE_EXPIRING")).toBe(false)
		expect(footNote(2)).toBe("2 unsaved changes")
	})

	it("reads the preview's fields and the subtitle as the boards do", () => {
		const money = (n: number) => `$${n.toLocaleString("en-US")}`
		expect(changeLabel(POLICY, "INSURANCE_EXPIRING.days")).toBe("Insurance Expiring · Days")
		expect(changeValue(POLICY, "INSURANCE_EXPIRING.days", 45, money)).toBe("45 days")
		expect(changeValue(POLICY, "AUTO_LIABILITY_BELOW_MINIMUM.amount", 0, money)).toBe("No minimum")
		expect(changeValue(POLICY, "X.action", "Block", money)).toBe("Block")
		expect(policySubtitle(POLICY, "18 Dec 2026")).toBe(
			"Also used for carriers with no USDOT or MC. Last saved 18 Dec 2026 by Anupam V.",
		)
		expect(
			moveNames({
				from: "compliant",
				to: "warning",
				count: 5,
				carriers: [
					{ name: "a", title: "A" },
					{ name: "b", title: null },
				],
			}),
		).toBe("A, b and 3 more")
	})
})

describe("the policy section (boards 186-189)", () => {
	const mountIt = (policy = POLICY) =>
		mount(PolicySection, {
			props: { policy, regionTitle: "United States", regulator: "FMCSA", draft: policyDraftOf(policy) },
		})

	it("lists the locked rules, each rule's action and count, and the carrier states", () => {
		const w = mountIt()
		expect(w.text()).toContain("United States · Compliance Policy")
		expect(w.text()).toContain("Do Not Use · Out of Service")
		expect(w.text()).not.toContain("Carrier Inactive")
		expect(w.text()).toContain("212 carriers. If several rules match, the strictest one sets the state.")
		const expired = w.get('[data-rule="INSURANCE_EXPIRED"]')
		expect(expired.get('[data-action="Warn"]').attributes("disabled")).toBeDefined() // Block or Review only
		expect(expired.get('[data-action="Review"]').attributes("aria-checked")).toBe("true")
		const boc3 = w.get('[data-rule="BOC3_MISSING"]')
		expect(boc3.text()).toContain("Needs FMCSA Data")
		expect(boc3.get('[data-action="Review"]').attributes("disabled")).toBeDefined()
		const save = w.findAll("button").find((b) => b.text() === "Save Policy")!
		expect(save.attributes("disabled")).toBeDefined() // nothing changed yet
	})

	it("marks a change, says at once that Block has no override, and counts unsaved changes", async () => {
		const w = mountIt()
		await w.get('[data-rule="INSURANCE_EXPIRED"] [data-action="Block"]').trigger("click")
		const draft = w.emitted("update:draft")!.at(-1)![0] as ReturnType<typeof policyDraftOf>
		await w.setProps({ draft })
		expect(w.text()).toContain("Block has no override.")
		expect(w.text()).toContain("Today that's 1 carrier.")
		expect(w.text()).toContain("1 unsaved change")
		expect(w.get('[data-rule="INSURANCE_EXPIRED"]').classes().join(" ")).toContain("inset")
		await w.get('[data-rule="INSURANCE_EXPIRING"] input').setValue("45")
		expect(
			(w.emitted("update:draft")!.at(-1)![0] as ReturnType<typeof policyDraftOf>).INSURANCE_EXPIRING.limit,
		).toBe("45")
		// From Off, the saved rule reports no one: the count would be wrong, so the preview gives it.
		const off = { ...draft, BOC3_MISSING: { action: "Block" as const, limit: "" } }
		await w.setProps({
			draft: { ...off, AUTO_LIABILITY_BELOW_MINIMUM: { action: "Block" as const, limit: "500000" } },
		})
		expect(
			w.get('[data-rule="AUTO_LIABILITY_BELOW_MINIMUM"]').element.nextElementSibling?.textContent,
		).toContain("Save Policy shows which carriers it blocks.")
	})

	it("is read-only for those who can't edit (board 189)", () => {
		const w = mountIt({ ...POLICY, can_edit: false })
		expect(w.find('[role="radiogroup"]').exists()).toBe(false)
		expect(w.find("input").exists()).toBe(false)
		expect(w.get('[data-rule="INSURANCE_EXPIRING"]').text()).toContain("30")
		expect(w.text()).toContain("Only a TMS Admin or System Manager can change it.")
	})
})

describe("the effect on carriers (board 188)", () => {
	it("shows the moves as badges and the server's other notes", () => {
		const result = {
			ok: true,
			effect: [
				{
					from: "review",
					to: "blocked",
					count: 2,
					carriers: [
						{ name: "h", title: "Harbor Line Freight" },
						{ name: "m", title: "Mesa Valley Trucking" },
					],
				},
			],
			preview: {
				changes: [],
				notifications: [
					"2 carriers go from Review to Blocked: Harbor Line Freight, Mesa Valley Trucking.",
					"Block has no override: no one can tender or dispatch a carrier this rule blocks.",
					"Carriers that become Blocked have 3 open loads (L-1, L-2, L-3): they stay on them.",
				],
			},
		}
		const w = mount(PolicyEffect, { props: { result } })
		expect(w.text()).toContain("Harbor Line Freight, Mesa Valley Trucking")
		expect(w.text()).not.toContain("2 carriers go from Review to Blocked") // shown as badges instead
		expect(w.text()).toContain("3 open loads (L-1, L-2, L-3)")
		const none = mount(PolicyEffect, {
			props: {
				result: {
					ok: true,
					effect: [],
					preview: { changes: [], notifications: ["Judged by US.", "No carrier changes state."] },
				},
				skip: 1,
			},
		})
		expect(none.text()).toContain("Judged by US.")
		expect(none.text()).toContain("No carrier changes state.")
	})
})
