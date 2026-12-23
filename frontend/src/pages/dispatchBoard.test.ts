// @vitest-environment happy-dom
// Dispatch Board (brief 0036, board 43): Needs a Carrier rows, the cards by state, and Tender from the best match.
import { describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { createMemoryHistory, createRouter } from "vue-router"
import { defineComponent, h } from "vue"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h: hh } = await import("vue")
	const pass = dc({
		setup:
			(_p, { slots }) =>
			() =>
				hh("div", slots.default?.()),
	})
	return {
		Button: dc({
			props: { label: String, disabled: Boolean },
			emits: ["click"],
			setup:
				(p, { emit }) =>
				() =>
					hh("button", { disabled: p.disabled, onClick: () => emit("click") }, p.label),
		}),
		TabButtons: dc({
			props: { options: Array, modelValue: String },
			emits: ["update:modelValue"],
			setup:
				(p, { emit }) =>
				() =>
					hh(
						"div",
						(p.options as { value: string; label: string }[]).map((o) =>
							hh(
								"button",
								{ "data-tab": o.value, onClick: () => emit("update:modelValue", o.value) },
								o.label,
							),
						),
					),
		}),
		Textarea: pass,
		TextInput: pass,
		Select: pass,
		Dialog: Object.assign(pass, { Title: pass }),
		toast: { success: vi.fn(), error: vi.fn() },
	}
})

const BOARD = {
	day: "2026-12-23",
	days: ["2026-12-23", "2026-12-24"],
	counts: { pickups: 3, needs_carrier: 2, not_dispatched: 1, problems: 0 },
	shown: 3,
	truncated: false,
	can_tender: true,
	needs_carrier: [
		{
			load: "l1",
			load_number: "L-00042",
			status: "Planning",
			origin_place: "Dallas, TX",
			destination_place: "Atlanta, GA",
			shipper_title: "Acme Retail",
			equipment_type: "Dry Van",
			miles: 781,
			pickup_local: "2026-12-23 08:00:00",
			due_minutes: 120,
			currency: "USD",
			total_sell: 2300,
			target_buy: 1955,
			match: {
				carrier: "c1",
				carrier_title: "Ridgeline Freight",
				compliance: "compliant",
				compliance_reasons: [],
				lane_loads: 23,
				on_time_pct: 96,
				offer: 1850,
			},
			tender: null,
		},
		{
			load: "l2",
			load_number: "L-00078",
			status: "Planning",
			origin_place: "Phoenix, AZ",
			destination_place: "Denver, CO",
			shipper_title: null,
			equipment_type: null,
			miles: null,
			pickup_local: "2026-12-23 16:00:00",
			due_minutes: 600,
			currency: "USD",
			total_sell: 2450,
			target_buy: 2082.5,
			match: null,
			tender: null,
		},
	],
	timeline: [
		{
			hour: "08:00",
			cards: [
				{
					load: "l1",
					load_number: "L-00042",
					status: "Planning",
					state: "no_carrier",
					origin_place: "Dallas, TX",
					destination_place: "Atlanta, GA",
					carrier_title: null,
					tender_carrier_title: null,
					problem: null,
				},
				{
					load: "l3",
					load_number: "L-00063",
					status: "Covered",
					state: "covered",
					origin_place: "Nashville, TN",
					destination_place: "Charlotte, NC",
					carrier_title: "Ridgeline Freight",
					tender_carrier_title: null,
					problem: null,
				},
			],
		},
		{
			hour: "16:00",
			cards: [
				{
					load: "l2",
					load_number: "L-00078",
					status: "Planning",
					state: "problem",
					origin_place: "Phoenix, AZ",
					destination_place: "Denver, CO",
					carrier_title: null,
					tender_carrier_title: null,
					problem: "No delivery stop with a location",
				},
			],
		},
	],
}
const get = vi.fn(async (...[method]: [string, unknown?]) => {
	if (method === "vecto.api.dispatch.board") return BOARD
	if (method === "vecto.api.capacity.search") return { day: BOARD.day, items: [], can_post: true }
	return { day: BOARD.day, drivers: [], vehicles: [], can_plan: true }
})
vi.mock("@/api", async (orig) => ({
	...(await orig<typeof import("@/api")>()),
	get: (method: string, args: unknown) => get(method, args),
	post: vi.fn(),
}))

import DispatchBoard from "./DispatchBoard.vue"

async function mountBoard() {
	setActivePinia(createPinia())
	const page = defineComponent({ render: () => h("div") })
	const router = createRouter({
		history: createMemoryHistory(),
		routes: [
			{ path: "/", component: page },
			{ path: "/loads/:loadRef/:tab?", name: "load", component: page },
			{ path: "/carriers/:carrierId", name: "carrier", component: page },
		],
	})
	const teleport = document.createElement("div")
	teleport.id = "page-actions"
	document.body.appendChild(teleport)
	const w = mount(DispatchBoard, {
		global: {
			plugins: [router],
			stubs: { NewLoadDialog: true, NewRecordDialog: true, TenderDialog: true, WritePreviewDialog: true },
		},
		attachTo: document.body,
	})
	await flushPromises()
	return { w, router }
}

describe("DispatchBoard", () => {
	it("pins loads that need a carrier with the best match, and colours cards by state", async () => {
		const { w } = await mountBoard()
		const rows = w.findAll('[data-part="vecto.dispatch.needs-carrier"] li')
		expect(rows).toHaveLength(2)
		expect(rows[0].text()).toContain("Dallas, TX → Atlanta, GA")
		expect(rows[0].text()).toMatch(/Ridgeline Freight · \$1,850(\.00)?/)
		expect(rows[0].text()).toMatch(/Target \$1,955(\.00)?/)
		expect(rows[1].text()).toContain("No compliant match yet")
		const tender = (i: number) => rows[i].findAll("button").find((b) => b.text() === "Tender")!
		expect(tender(0).attributes("disabled")).toBeUndefined()
		expect(tender(1).attributes("disabled")).toBeDefined()

		const states = w
			.findAll('[data-part="vecto.dispatch.timeline"] [data-state]')
			.map((c) => c.attributes("data-state"))
		expect(states).toEqual(["no_carrier", "covered", "problem"])
		expect(w.find('[data-state="problem"]').text()).toContain("No delivery stop with a location")
		expect(w.find('[data-state="covered"]').text()).toContain("Not Dispatched")
		w.unmount()
	})

	it("reads the board again for another day and for My Loads", async () => {
		const { w } = await mountBoard()
		get.mockClear()
		await w.find('[data-tab="2026-12-24"]').trigger("click")
		await flushPromises()
		expect(get).toHaveBeenCalledWith("vecto.api.dispatch.board", { day: "2026-12-24", mine: 0 })
		await w.find('[data-tab="mine"]').trigger("click")
		await flushPromises()
		expect(get).toHaveBeenCalledWith("vecto.api.dispatch.board", { day: "2026-12-24", mine: 1 })
		w.unmount()
	})

	it("says when it lists only the first loads of a busy day", async () => {
		Object.assign(BOARD, { shown: 2, truncated: true })
		const { w } = await mountBoard()
		expect(w.find('[data-part="vecto.dispatch.truncated"]').text()).toContain(
			"Showing the first 2 of 3 pickups",
		)
		Object.assign(BOARD, { shown: 3, truncated: false })
		w.unmount()
	})

	it("opens the load's Tender tab from Find Carriers", async () => {
		const { w, router } = await mountBoard()
		const find = w
			.findAll('[data-part="vecto.dispatch.needs-carrier"] li')[0]
			.findAll("button")
			.find((b) => b.text() === "Find Carriers")!
		await find.trigger("click")
		await flushPromises()
		expect(router.currentRoute.value.fullPath).toBe("/loads/L-00042/tender")
		w.unmount()
	})
})
