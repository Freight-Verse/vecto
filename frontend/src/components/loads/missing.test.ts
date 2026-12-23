// @vitest-environment happy-dom
// What's missing on a load (brief 0032 part 2, boards 199–201).
import { describe, expect, it, vi } from "vitest"
import { mount } from "@vue/test-utils"

const push = vi.fn()
vi.mock("vue-router", () => ({ useRouter: () => ({ push }) }))

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	return {
		// Like Frappe UI: `label` wins over aria-label; slot text is shown as is.
		Button: dc({
			inheritAttrs: false,
			props: { label: String },
			emits: ["click"],
			setup:
				(p, { emit, attrs, slots }) =>
				() =>
					h(
						"button",
						{ "aria-label": p.label ?? attrs["aria-label"], onClick: () => emit("click") },
						p.label ?? slots.default?.(),
					),
		}),
		// Open or not, the trigger and the body render, so the test reads both.
		Popover: dc({
			name: "Popover",
			props: { open: Boolean },
			emits: ["update:open"],
			setup:
				(p, { slots }) =>
				() =>
					h("div", [slots.trigger?.(), p.open ? h("div", { class: "body" }, slots.default?.()) : null]),
		}),
	}
})

import MissingSummary from "./MissingSummary.vue"
import MissingList from "./MissingList.vue"
import {
	dispatchMove,
	fixLabel,
	fixRoute,
	fixSection,
	missingTitle,
	worst,
	type Missing,
} from "@/loadMissing"

const COVERED: Missing = {
	next_category: "Dispatched",
	count: 2,
	items: [
		{
			code: "INSURANCE_ENDS_BEFORE_DELIVERY",
			severity: "danger",
			message: "Ridgeline Freight's cargo insurance ends on 01-05-2027, before delivery",
			detail: "Ridgeline Freight · delivery 01-06-2027",
			fix: { tab: "tender", action: "carrier", carrier: "c-1", stop: null },
		},
		{
			code: "NO_BUY_RATE",
			severity: "warning",
			message: "No buy rate",
			detail: "Needed for Dispatched",
			fix: { tab: "tender", action: null, carrier: null, stop: null },
		},
	],
}
const WARN: Missing = { ...COVERED, count: 1, items: [COVERED.items[1]] }
const NONE: Missing = { next_category: "Dispatched", count: 0, items: [] }

describe("loadMissing", () => {
	it("moves a not-dispatched load to the first Dispatched status it may take (#241)", () => {
		const t = (status: string, category: string) => ({ status, category })
		expect(
			dispatchMove([
				t("Cancelled", "Cancelled"),
				t("Out for Pickup", "Dispatched"),
				t("Dispatched", "Dispatched"),
			]),
		).toBe("Out for Pickup")
		expect(dispatchMove([t("Cancelled", "Cancelled")])).toBeNull()
	})

	it("words the summary from the worst severity and the next category", () => {
		expect([worst(COVERED), worst(WARN), worst(NONE), worst(null)]).toEqual(["danger", "warning", null, null])
		expect(missingTitle(COVERED)).toBe("Missing for Dispatched")
	})

	it("names each fix and says where it goes", () => {
		const fix = (action: string | null, tab = "tender") => ({ tab, action, carrier: "c-1" }) as never
		expect(
			["tender", "dispatch", "carrier", "invoice", "bill", "pod", "stop_time", null].map((a) =>
				fixLabel(fix(a)),
			),
		).toEqual([
			"Tender",
			"Dispatch",
			"Open Carrier",
			"Create Invoice",
			"Create Carrier Bill",
			"Mark POD Received",
			"Record Actual Time",
			"Open Tender and Dispatch",
		])
		expect(fixLabel(fix(null, "details"))).toBe("Open Details")
		expect([fixSection(fix("dispatch")), fixSection(fix("bill")), fixSection(fix(null))]).toEqual([
			"dispatch",
			"billing-carrier",
			null,
		])
		expect(fixRoute(fix("carrier"), "L-1")).toEqual({ name: "carrier", params: { carrierId: "c-1" } })
		expect(fixRoute(fix("invoice", "billing"), "L-1")).toEqual({
			name: "load",
			params: { loadRef: "L-1", tab: "billing" },
			query: { fix: "invoice" },
		})
		expect(fixRoute({ tab: "details", action: "stop_time", carrier: null, stop: "s-2" }, "L-1")).toEqual({
			name: "load",
			params: { loadRef: "L-1", tab: undefined },
			query: { fix: "stop_time", stop: "s-2" },
		})
		expect(fixRoute(fix(null, "details"), "L-1")).toEqual({
			name: "load",
			params: { loadRef: "L-1", tab: undefined },
		})
	})
})

describe("MissingSummary", () => {
	it("says Nothing Missing when the list is empty", () => {
		const w = mount(MissingSummary, { props: { missing: NONE } })
		expect(w.text()).toBe("Nothing Missing")
		expect(w.find("button").exists()).toBe(false)
	})

	it("shows the count in the worst severity's tint and opens the list, danger first", async () => {
		const w = mount(MissingSummary, { props: { missing: COVERED } })
		const trigger = w.find('button[aria-haspopup="dialog"]')
		expect(trigger.text()).toBe("2 Missing")
		expect(trigger.classes()).toContain("bg-vecto-danger-tint")
		expect(
			mount(MissingSummary, { props: { missing: WARN } })
				.find("button")
				.classes(),
		).toContain("bg-vecto-warning-tint")
		await w.findComponent({ name: "Popover" }).vm.$emit("update:open", true)
		const body = w.find('[role="dialog"]')
		expect(body.attributes("aria-label")).toBe("Missing for Dispatched")
		expect(body.text()).toContain("They never block a status change.")
		const rows = body.findAll("li")
		expect(rows[0].text()).toContain("Danger · Ridgeline Freight · delivery 01-06-2027")
		expect(rows[1].text()).toContain("Warning · Needed for Dispatched")
		// The button names the fix; its accessible name says which item
		const fixButton = rows[0].find("button")
		expect(fixButton.text()).toBe("Open Carrier")
		expect(fixButton.attributes("aria-label")).toBe(`Open Carrier: ${COVERED.items[0].message}`)
		await fixButton.trigger("click")
		expect(w.emitted("fix")?.[0]).toEqual([COVERED.items[0]])
	})
})

describe("MissingList compact", () => {
	it("keeps one line per item, the severity as the icon's name", () => {
		const w = mount(MissingList, { props: { missing: COVERED, compact: true } })
		const first = w.findAll("li")[0]
		expect(first.find('[role="img"]').attributes("aria-label")).toBe("Danger")
		expect(first.text()).not.toContain("Ridgeline Freight · delivery")
	})
})

describe("LoadPreview's Missing list", () => {
	it("shows the count and opens the load page on the fix's tab", async () => {
		vi.stubGlobal(
			"fetch",
			vi.fn().mockResolvedValue({
				ok: true,
				json: async () => ({
					message: { name: "id-1", allowed_transitions: [], recent_status_log: [], missing: WARN },
				}),
			}),
		)
		const { default: LoadPreview } = await import("@/components/loads/LoadPreview.vue")
		const row = { name: "id-1", load_number: "L-00042", status: "Covered" }
		const w = mount(LoadPreview, {
			props: { row, currency: "USD", overlay: false } as never,
			global: { stubs: { LoadGlance: true, StatusBadge: true } },
		})
		await new Promise((r) => setTimeout(r))
		const section = w.find('section[aria-labelledby="pv-missing"]')
		expect(section.text()).toContain("Missing for Dispatched")
		expect(section.text()).toContain("1")
		await section.find("li button").trigger("click")
		expect(push).toHaveBeenCalledWith({ name: "load", params: { loadRef: "L-00042", tab: "tender" } })
	})
})
