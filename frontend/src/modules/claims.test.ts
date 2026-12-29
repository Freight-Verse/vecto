import { describe, expect, it, vi } from "vitest"

vi.mock("@/api", () => ({ post: vi.fn(async (method: string, args: unknown) => ({ method, args })) }))

import { post } from "@/api"
import { formatDate } from "@/list/format"
import { claimChanges, claimDraft, createClaimSave, newLine } from "@/claimEdit"
import {
	actionButtons,
	actionArgs,
	CLAIM_ACTIONS,
	confirmPins,
	claimColumns,
	CLAIM_GROUPS,
	CLAIM_SORTS,
	claimSearchArgs,
	deadlineRows,
	editableFields,
	lineAmount,
	lineSource,
	lineText,
	responsibleText,
	stepNote,
	tiles,
	type ClaimDetail,
} from "@/modules/claims"

function claim(over: Partial<ClaimDetail> = {}): ClaimDetail {
	return {
		name: "c1",
		claim_number: "CL-0019",
		status: "Collecting Evidence",
		status_category: "Collecting Evidence",
		status_color: "gray",
		claim_type: "Damage",
		what_happened: "4 pallets crushed",
		reported_by: "Consignee",
		reported_on: "2026-12-11 15:20:00",
		responsible_party: "Carrier",
		responsible_carrier: "car1",
		responsible_carrier_title: "Pecos Valley Carriers",
		why: null,
		insurer: null,
		policy_number: null,
		customer_remedy: null,
		file_to: "claims@pecos.example",
		notes: null,
		load: "l1",
		load_number: "L-00057",
		carrier: "car1",
		carrier_title: "Pecos Valley Carriers",
		shipper: "s1",
		shipper_title: "Brightline Home",
		currency: "USD",
		lines: [
			{
				name: "r1",
				kind: "Product",
				description: "4 pallets",
				amount: 4816.8,
				source: "Invoice",
				claimed: 1,
			},
			{ name: "r2", kind: "Salvage", description: "Salvage", amount: 600, source: "Quote", claimed: 1 },
			{ name: "r3", kind: "Freight", description: "Freight", amount: 300, source: null, claimed: 0 },
		],
		payments: [],
		claimed_amount: 4816.8,
		salvage_amount: 600,
		freight_amount: 0,
		net_claim: 4216.8,
		paid_amount: 0,
		insurance_limit: 100000,
		insurance_currency: "USD",
		over_insurance: false,
		filed_on: null,
		acknowledged_on: null,
		decided_on: null,
		settled_on: null,
		denied_reason: null,
		deadlines: { file_by: "2027-09-10", acknowledge_by: null, decide_by: null },
		next_deadline: "2027-09-10",
		rules: { file_months: 9, acknowledge_days: 30, decide_days: 120 },
		progress: [
			{ step: "reported", label: "Reported", on: "2026-12-11 15:20:00", done: true },
			{ step: "filed", label: "Filed With Carrier", on: null, done: false },
			{ step: "settled", label: "Settled", on: null, done: false },
		],
		attachments: [],
		modified: "2026-12-29 10:00:00",
		can_edit: true,
		actions: ["save", "file"],
		url: "/vecto/claims/CL-0019",
		...over,
	}
}

describe("claim amounts (board 84)", () => {
	it("shows the four tiles from the server's amounts, salvage as negative", () => {
		const t = tiles(claim())
		expect(t.map((x) => x.key)).toEqual(["claimed", "salvage", "net", "paid"])
		expect(t[0].value).toBe("$4,816.80")
		expect(t[0].note).toBe("1 line")
		expect(t[1].value).toBe("−$600.00")
		expect(t[2].value).toBe("$4,216.80")
		expect(t[2].note).toBe("not sent yet")
		expect(t[3].note).toBe("not filed yet")
	})
	it("reads a line not claimed as $0 and says so; salvage comes off", () => {
		const [product, salvage, freight] = claim().lines
		expect(lineAmount(product, "USD")).toBe("$4,816.80")
		expect(lineAmount(salvage, "USD")).toBe("−$600.00")
		expect(lineAmount(freight, "USD")).toBe("$300.00") // as recorded; the net claim leaves it out
		expect(lineSource(freight)).toBe("Not claimed")
		expect(lineSource({ ...freight, source: "Rate con" })).toBe("Rate con · not claimed")
		expect(lineSource(product)).toBe("Invoice")
		// Salvage not claimed comes off nothing, as on the server.
		expect(lineAmount({ ...salvage, claimed: 0 }, "USD")).toBe("$600.00")
	})
	it("lists every stored part of a line in the save preview", () => {
		const [, , freight] = claim().lines
		expect(lineText(freight, "USD")).toBe("Freight · Freight · $300.00 · — · not claimed")
	})
	it("names who pays: the carrier, or the party", () => {
		expect(responsibleText(claim())).toBe("Pecos Valley Carriers")
		expect(responsibleText(claim({ responsible_party: "Shipper" }))).toBe("Shipper")
	})
})

describe("deadlines and progress", () => {
	it("shows the rules until the claim is filed, then the dates", () => {
		const before = deadlineRows(claim())
		expect(before.map((d) => d.value)).toEqual([
			formatDate("2027-09-10"),
			"30 days after filing",
			"120 days after filing",
		])
		const filed = deadlineRows(
			claim({
				filed_on: "2026-12-20",
				deadlines: { file_by: "2027-09-10", acknowledge_by: "2027-01-19", decide_by: "2027-04-19" },
			}),
		)
		expect(filed[0].done).toBe(true)
		expect(filed[1].value).toBe(formatDate("2027-01-19"))
		expect(filed[1].value).toContain("2027")
	})
	it("a settled or denied claim has nothing outstanding", () => {
		for (const status_category of ["Settled", "Denied"] as const)
			expect(deadlineRows(claim({ status_category, filed_on: "2026-12-20" })).every((d) => d.done)).toBe(true)
	})
	it("a reopened claim keeps showing its payments", () => {
		const paid = claim({
			payments: [
				{ name: "p1", idx: 1, paid_on: "2026-12-21", amount: 100, payer: "Carrier", reference: null },
			],
			paid_amount: 100,
		})
		expect(tiles(paid)[3].note).toBe("1 payment")
	})
	it("uses the settings' months when the load has no delivery date yet", () => {
		const rows = deadlineRows(claim({ deadlines: { file_by: null, acknowledge_by: null, decide_by: null } }))
		expect(rows[0].value).toBe("9 months after delivery")
	})
	it("says Not yet for filing and a dash for the rest", () => {
		const [reported, filed, settled] = claim().progress
		expect(stepNote(reported)).toBe(formatDate("2026-12-11"))
		expect(stepNote(filed)).toBe("Not yet")
		expect(stepNote(settled)).toBe("—")
	})
})

describe("what can change", () => {
	it("before filing: details and lines; after: the carrier's dates and notes; else nothing", () => {
		expect(editableFields(claim()).has("lines")).toBe(true)
		const filed = editableFields(claim({ can_edit: false, actions: ["save", "settle"] }))
		expect([...filed].sort()).toEqual(["acknowledged_on", "decided_on", "notes"])
		expect(editableFields(claim({ can_edit: false, actions: [] })).size).toBe(0)
	})
	it("sends only what this stage lets a save change", () => {
		const c = claim({ can_edit: false, actions: ["save", "settle"] })
		const original = claimDraft(c)
		const draft = claimDraft(c)
		draft.fields.why = "edited"
		draft.fields.acknowledged_on = "2026-12-22"
		expect(claimChanges(original, draft, c)).toEqual({ acknowledged_on: "2026-12-22" })
	})
	it("sends every line when one changes, and a new line is a claimed product", () => {
		const c = claim()
		const original = claimDraft(c)
		const draft = claimDraft(c)
		draft.tables.lines.push({ ...newLine(), description: "Pallet 9", amount: 50 })
		const changes = claimChanges(original, draft, c)
		const lines = changes.lines as Record<string, unknown>[]
		expect(lines).toHaveLength(4)
		expect(lines[3]).toMatchObject({ kind: "Product", claimed: 1, description: "Pallet 9" })
		expect(lines[0]).toMatchObject({ name: "r1" })
	})
	it("saves with values, the claim and its modified", async () => {
		const save = createClaimSave("CL-0019")
		await save.runPreview({ why: "x" }, "m1")
		expect(post).toHaveBeenCalledWith(
			"vecto.api.claim.save",
			expect.objectContaining({ name: "CL-0019", values: { why: "x" }, modified: "m1", dry_run: true }),
		)
	})
})

describe("actions and list", () => {
	it("orders the server's actions with the primary one last", () => {
		expect(actionButtons(["save", "file"])).toEqual(["file"])
		expect(actionButtons(["save", "record_payment", "settle", "deny"])).toEqual([
			"deny",
			"record_payment",
			"settle",
		])
		expect(actionButtons(["reopen"])).toEqual(["reopen"])
	})
	it("each action calls its own tool; Deny needs a reason", () => {
		const c = claim()
		expect(CLAIM_ACTIONS.file(c).method).toBe("vecto.api.claim.file")
		expect(CLAIM_ACTIONS.deny(c).reason).toBe(true)
		expect(CLAIM_ACTIONS.settle(c).reason).toBeUndefined()
	})
	it("shows amounts to the cent, so the export keeps them", () => {
		const amount = claimColumns().find((c) => c.key.endsWith(".amount"))!
		const row = { net_claim: 100.49, currency: "USD" } as Parameters<typeof amount.value>[0]
		expect(amount.value(row)).toBe("$100.49")
	})
	it("groups only by fields the server sorts by", () => {
		const sortable = new Set(CLAIM_SORTS.map((s) => s.field))
		for (const g of CLAIM_GROUPS) expect(sortable.has(g.field), g.key).toBe(true)
	})
	it("a status filter keeps the view shown", () => {
		expect(claimSearchArgs("open", [])).toEqual({ view: "open" })
		expect(claimSearchArgs("open", [{ field: "status", op: "Is", value: "Settled" }])).toEqual({
			view: "open",
			status: "Settled",
		})
		expect(claimSearchArgs("all", [{ field: "carrier", op: "Is", value: "car1" }])).toEqual({
			view: "all",
			carrier: "car1",
		})
	})
	it("files only the ticked attachments and confirms the email previewed", () => {
		const c = claim({
			attachments: [
				{ name: "f1", file_name: "a.png", file_url: "/a", file_size: 1, is_image: true },
				{ name: "f2", file_name: "b.png", file_url: "/b", file_size: 1, is_image: true },
			],
		} as Partial<ClaimDetail>)
		const inputs = {
			picked: new Set(["f2"]),
			amount: "",
			paidOn: "",
			payer: "Carrier",
			reference: "",
			reason: "",
		}
		expect(actionArgs("file", c, inputs)).toEqual({ name: c.name, modified: c.modified, attachments: ["f2"] })
		expect(confirmPins("file", c, { confirm: "tok" })).toEqual({ confirm: "tok" })
	})
	it("records the payment previewed, on the day previewed", () => {
		const c = claim()
		const inputs = {
			picked: new Set<string>(),
			amount: "250",
			paidOn: "",
			payer: "Insurer",
			reference: " R1 ",
			reason: "",
		}
		expect(actionArgs("record_payment", c, inputs)).toEqual({
			name: c.name,
			modified: c.modified,
			amount: 250,
			paid_on: null,
			payer: "Insurer",
			reference: "R1",
		})
		const paid = { name: "p", idx: 1, paid_on: "2026-12-29", amount: 250, payer: "Insurer", reference: "R1" }
		expect(confirmPins("record_payment", c, { claim: { ...c, payments: [...c.payments, paid] } })).toEqual({
			paid_on: "2026-12-29",
		})
	})
})
