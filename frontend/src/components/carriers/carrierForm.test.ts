// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest"
import { mount } from "@vue/test-utils"

vi.mock("frappe-ui", async () => {
	const { h } = await import("vue")
	const input = (props: { modelValue?: unknown }) => h("input", { value: props.modelValue ?? "" })
	const button = (props: { label?: string; onClick?: () => void; "data-part"?: string; href?: string }) =>
		h(
			"button",
			{ onClick: props.onClick, "data-part": props["data-part"], "data-href": props.href },
			props.label,
		)
	return { TextInput: input, Select: input, DatePicker: input, Button: button, toast: { success: vi.fn() } }
})

const { get } = vi.hoisted(() => ({ get: vi.fn() }))
vi.mock("@/api", () => ({
	get,
	ApiError: class ApiError extends Error {
		errors: { code: string; message: string; hint?: string }[]
		constructor(errors: { code: string; message: string; hint?: string }[]) {
			super(errors[0].message)
			this.errors = errors
		}
	},
}))

import CarrierComplianceTab from "./CarrierComplianceTab.vue"
import CarrierFmcsaPanel from "./CarrierFmcsaPanel.vue"
import CarrierLookup from "./CarrierLookup.vue"
import { ApiError } from "@/api"
import type { CarrierDetail, RegistryCheckRow } from "@/types"

const STUBS = { global: { stubs: { WritePreviewDialog: true, RouterLink: { template: "<a><slot /></a>" } } } }

const carrier = {
	name: "c1",
	carrier_name: "Mesa Freight",
	compliance: "review",
	authority_status: "Active",
	safety_rating: "Satisfactory",
	status: "Inactive",
	auto_liability_amount: 1000000,
	auto_liability_expiry: "2027-10-01",
	cargo_insurance_amount: 100000,
	cargo_insurance_expiry: "2027-01-05",
	compliance_detail: {
		state: "review",
		reasons: [{ code: "CARRIER_INACTIVE", message: "The carrier is Inactive.", field: "status" }],
		insurance: {
			auto: { amount: 1000000, expiry: "2027-10-01", days_left: 290, state: "ok" },
			cargo: { amount: 100000, expiry: "2027-01-05", days_left: 20, state: "expiring" },
		},
		documents: [
			{ type: "W-9", required: true, has_expiry: false, on_file: true, expiry: null, state: "ok" },
			{
				type: "Carrier Agreement",
				required: true,
				has_expiry: false,
				on_file: false,
				expiry: null,
				state: "missing",
			},
			{
				type: "Operating Authority Letter",
				required: false,
				has_expiry: false,
				on_file: false,
				expiry: null,
				state: "not_on_file",
			},
		],
		blocked_by: null,
		last_check: null,
		history: [],
		registry_configured: true,
		can_run_check: true,
		registry_url: null,
	},
	dot_number: "99000104",
	mc_number: "MC-9900104",
	allowed_to_operate: "Not Checked",
	out_of_service: false,
} as unknown as CarrierDetail

const found: RegistryCheckRow = {
	event: null,
	snapshot: "s2",
	checked_at: "2026-12-19 07:00:00",
	checked_by: "demo.dispatcher@example.com",
	checked_by_title: "Demo Dispatcher",
	result: "Found",
	source: "FMCSA",
	reused_until: "2026-12-20 07:00:00",
	error_message: null,
	changes: [{ field: "out_of_service", from: 0, to: 1 }],
}

function withChecks(history: RegistryCheckRow[], extra: Partial<CarrierDetail> = {}): CarrierDetail {
	return {
		...carrier,
		...extra,
		compliance_detail: {
			...carrier.compliance_detail,
			history,
			last_check: history[0] ?? null,
			registry_url: "https://safer.example/99000104",
		},
	} as CarrierDetail
}
describe("CarrierComplianceTab", () => {
	it("shows the state, its reasons and each check; documents not required and not on file are left out", () => {
		const w = mount(CarrierComplianceTab, {
			props: { carrier, editable: false, fieldErrors: {}, currency: "USD", draft: null },
			...STUBS,
		})
		expect(w.text()).toContain("Review")
		expect(w.text()).toContain("The carrier is Inactive.")
		expect(w.text()).toContain("Expires in 20 days")
		expect(w.text()).toContain("Missing")
		expect(w.text()).not.toContain("Operating Authority Letter")
		expect(w.text()).toContain("Only a Carrier Manager or TMS Admin can change compliance.")
		expect(w.find("input").exists()).toBe(false)
	})

	it("lets a carrier manager edit the compliance fields", () => {
		const draft = { fields: { authority_status: "Active" }, tables: {} }
		const w = mount(CarrierComplianceTab, {
			props: { carrier, editable: true, fieldErrors: {}, currency: "USD", draft: draft as never },
			...STUBS,
		})
		expect(w.findAll("input").length).toBe(7)
		expect(w.text()).not.toContain("can change compliance")
	})

	it("names the policy rule behind a reason and what the state means for dispatch (board 191)", () => {
		const warned = {
			...carrier,
			compliance_detail: {
				...carrier.compliance_detail,
				state: "warning",
				reasons: [
					{
						code: "AUTO_LIABILITY_BELOW_MINIMUM",
						message: "Auto liability is $750,000, below the $1,000,000 minimum.",
						field: "auto_liability_amount",
						action: "Warn",
						rule: "Auto Liability Below Minimum",
						region: "US",
						set_by_title: "Anupam V.",
						set_on: "2026-12-18 14:05:00",
					},
				],
				history: [
					{
						snapshot: null,
						checked_at: "2026-12-18 14:05:00",
						checked_by: "a@x",
						checked_by_title: "Anupam V.",
						result: "Policy",
						source: "Compliance Policy",
						reused_until: null,
						error_message: null,
						changes: [],
						event: {
							name: "ev1",
							carrier: "c",
							region: "US",
							checked_at: "2026-12-18 14:05:00",
							kinds: ["STATE_CHANGED", "POLICY_CHANGED"],
							changes: [],
							state_before: "compliant",
							state_after: "warning",
							message: "Auto liability is below the $1,000,000 minimum.",
							notified_count: 0,
							snapshot: null,
							compliance_policy: "p1",
							policy_change: "Policy change: Auto Liability Below Minimum, Off → Warn at $1,000,000",
						},
					},
				],
			},
		} as CarrierDetail
		const w = mount(CarrierComplianceTab, {
			props: { carrier: warned, editable: false, fieldErrors: {}, currency: "USD", draft: null },
			...STUBS,
		})
		expect(w.text()).toContain(
			"Region US · Compliance Policy: Auto Liability Below Minimum, Warn. Set by Anupam V. on",
		)
		// Check History shows the policy change that moved the carrier
		const row = w.get('[data-event="ev1"]')
		expect(row.text()).toContain("Policy")
		expect(row.text()).toContain("Compliant → Warning")
		expect(row.text()).toContain("Policy change: Auto Liability Below Minimum, Off → Warn at $1,000,000")
		expect(w.text()).toContain("For dispatch: Can be tendered and accept offers.")
	})
})

describe("CarrierFmcsaPanel (brief 0027)", () => {
	const panel = (c: CarrierDetail) => mount(CarrierFmcsaPanel, { props: { carrier: c }, ...STUBS })
	const check = (w: ReturnType<typeof panel>) =>
		w.find('[data-part="vecto.carrier.form.compliance.fmcsa.check"]')

	it("asks for the key when no region is set up, with no check button", () => {
		const w = panel({
			...carrier,
			compliance_detail: { ...carrier.compliance_detail, registry_configured: false },
		} as CarrierDetail)
		expect(w.text()).toContain("A TMS Admin adds the FMCSA key in Compliance Region.")
		expect(check(w).exists()).toBe(false)
		// Authority and safety still show, as entered by hand.
		expect(w.find('[data-part="vecto.carrier.form.compliance.fmcsa.authority"]').text()).toContain(
			"Entered by hand",
		)
		const old = panel({
			...withChecks([found]),
			compliance_detail: { ...withChecks([found]).compliance_detail, registry_configured: false },
		} as CarrierDetail)
		expect(check(old).exists()).toBe(false)
		expect(old.text()).toContain("by Demo Dispatcher")
	})

	it("offers the first check when never checked, and hides it from people who can't run one", () => {
		const w = panel(carrier)
		expect(w.text()).toContain("Never checked")
		expect(check(w).text()).toBe("Check FMCSA")
		expect(w.text()).toContain("Not checked yet")
		const readOnly = panel({
			...carrier,
			compliance_detail: { ...carrier.compliance_detail, can_run_check: false },
		} as CarrierDetail)
		expect(check(readOnly).exists()).toBe(false)
		expect(readOnly.text()).toContain(
			"Never checked. A Dispatcher, Carrier Manager or TMS Admin can run a check.",
		)
	})

	it("shows the last check with who ran it, the registry facts and the SAFER link", () => {
		const w = panel(withChecks([found], { out_of_service: true, allowed_to_operate: "No" }))
		expect(w.text()).toContain("by Demo Dispatcher")
		expect(w.text()).toContain("USDOT 99000104 · MC 9900104")
		expect(check(w).text()).toBe("Re-Run Check")
		const oos = w.find('[data-part="vecto.carrier.form.compliance.fmcsa.out_of_service"]')
		expect(oos.text()).toContain("Out of Service")
		expect(oos.text()).toContain("From FMCSA")
		expect(oos.classes()).toContain("bg-vecto-danger-tint")
		expect(w.find('[data-href="https://safer.example/99000104"]').exists()).toBe(true)
	})

	it("says the last check failed and offers Retry", () => {
		const failed = {
			...found,
			result: "Error" as const,
			error_message: "FMCSA didn't answer in time.",
			changes: [],
		}
		const w = panel(withChecks([failed]))
		expect(w.find('[role="alert"]').text()).toContain("FMCSA didn't answer in time.")
		expect(check(w).text()).toBe("Retry")
	})

	it("opens the preview dialog on Check FMCSA", async () => {
		const w = panel(carrier)
		await check(w).trigger("click")
		expect(w.findComponent({ name: "WritePreviewDialog" }).attributes("open")).toBe("true")
	})
})

describe("Check History (brief 0027)", () => {
	it("lists each check with its result and what changed", () => {
		const first = { ...found, snapshot: "s1", changes: null }
		const w = mount(CarrierComplianceTab, {
			props: {
				carrier: withChecks([found, first]),
				editable: false,
				fieldErrors: {},
				currency: "USD",
				draft: null,
			},
			...STUBS,
		})
		const rows = w.findAll('[data-part="vecto.carrier.form.compliance.history"] tbody tr')
		expect(rows.length).toBe(2)
		expect(rows[0].text()).toContain("Out of Service: No → Yes")
		expect(rows[1].text()).toContain("First check")
	})

	it("says never checked when there is no history", () => {
		const w = mount(CarrierComplianceTab, {
			props: { carrier, editable: false, fieldErrors: {}, currency: "USD", draft: null },
			...STUBS,
		})
		expect(w.find('[data-part="vecto.carrier.form.compliance.history"]').text()).toContain("Never checked.")
	})
})

describe("CarrierLookup (brief 0027)", () => {
	const match = {
		dot_number: "99000001",
		mc_number: "9900001",
		legal_name: "Test Fixture Prairie Freight LLC",
		dba_name: null,
		phone: "(217) 555-0100",
		address_line_1: "100 Sample Road",
		city: "Springfield",
		state: "IL",
		zip_code: "62701",
		allowed_to_operate: true,
		authority_status: "Active",
		safety_rating: "Satisfactory",
		out_of_service: false,
		existing_carrier: null,
	}

	it("looks up an MC number and fills the dialog with the match", async () => {
		get.mockResolvedValueOnce({ matches: [match] })
		const fill = vi.fn()
		const w = mount(CarrierLookup, { props: { fill }, ...STUBS })
		;(w.vm as unknown as { query: string }).query = "MC-9900001"
		await w.find("form").trigger("submit")
		await new Promise((r) => setTimeout(r))
		expect(get).toHaveBeenCalledWith("vecto.api.carrier.registry_lookup", {
			id_type: "mc",
			value: "MC-9900001",
		})
		await w
			.findAll("button")
			.find((b) => b.text() === "Use These Details")!
			.trigger("click")
		expect(fill).toHaveBeenCalledWith(
			expect.objectContaining({ carrier_name: "Test Fixture Prairie Freight LLC", phone: "+1-217-555-0100" }),
		)
	})

	it("links to a carrier already in Vecto instead of filling", async () => {
		get.mockResolvedValueOnce({
			matches: [{ ...match, existing_carrier: { name: "c9", carrier_name: "Prairie" } }],
		})
		const w = mount(CarrierLookup, { props: { fill: vi.fn() }, ...STUBS })
		;(w.vm as unknown as { query: string }).query = "99000001"
		await w.find("form").trigger("submit")
		await new Promise((r) => setTimeout(r))
		expect(w.text()).toContain("Already in Vecto: Prairie")
		expect(w.text()).not.toContain("Use These Details")
	})

	it("shows the registry's error and an empty result", async () => {
		get.mockRejectedValueOnce(
			new ApiError([{ code: "REGISTRY_UNAVAILABLE", message: "FMCSA didn't answer in time." }]),
		)
		const w = mount(CarrierLookup, { props: { fill: vi.fn() }, ...STUBS })
		;(w.vm as unknown as { query: string }).query = "99000001"
		await w.find("form").trigger("submit")
		await new Promise((r) => setTimeout(r))
		expect(w.find('[role="alert"]').text()).toContain("FMCSA didn't answer in time.")
		get.mockResolvedValueOnce({ matches: [] })
		await w.find("form").trigger("submit")
		await new Promise((r) => setTimeout(r))
		expect(w.text()).toContain("FMCSA has no carrier with this number.")
	})
})
