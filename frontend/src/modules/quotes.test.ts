import { describe, expect, it, vi } from "vitest"

vi.mock("@/api", () => ({ post: vi.fn(async (method: string, args: unknown) => ({ method, args })) }))

import { post } from "@/api"
import {
	actionButtons,
	barPosition,
	marginChoices,
	pickedSource,
	QUOTE_ACTIONS,
	quoteSearchArgs,
	sameMoney,
	sellForMargin,
	sourceAmounts,
	sourceRates,
	stateLine,
	type PriceSource,
	type QuoteDetail,
} from "@/modules/quotes"
import { createQuoteSave, newCharge, quoteChanges, quoteDraft, rebase, withPick } from "@/quoteEdit"

const contract: PriceSource = {
	source: "Contract",
	available: true,
	title: "RS-0007 Acme Retail 2026",
	sell: 2000,
	buy: 1600,
	detail: "Matched line 3",
	reason: null,
}
const recent: PriceSource = { ...contract, source: "Recent Loads", title: null, sell: 2010, buy: 1610 }
const market: PriceSource = {
	source: "Market Rate",
	available: false,
	title: null,
	sell: null,
	buy: null,
	detail: null,
	reason: "Needs a market data provider (planned)",
}

function quote(over: Partial<QuoteDetail> = {}): QuoteDetail {
	return {
		name: "q1",
		quote_number: "Q-1191",
		status: "Draft",
		status_category: "Draft",
		status_color: "Gray",
		shipper: "s1",
		shipper_title: "Acme Retail",
		contact: null,
		carrier: null,
		carrier_title: null,
		origin: "o",
		origin_title: "Dallas, TX · Acme DC",
		destination: "d",
		destination_title: "Atlanta, GA · Store 214",
		equipment_type: "Dry Van",
		equipment_title: "Dry Van",
		load_type: "FTL",
		pickup_date: "2026-12-21",
		weight: 40000,
		weight_uom: "lb",
		pieces: null,
		miles: null,
		commodity: null,
		currency: "USD",
		price_source: "Contract",
		rate_sheet_sell: null,
		rate_sheet_buy: null,
		quoted_sell_rate: 2000,
		quoted_buy_rate: 1600,
		fuel_percent: 16,
		fsc_sell: 320,
		fsc_buy: 256,
		accessorials: [],
		total_sell: 2395,
		total_buy: 1931,
		margin: 464,
		margin_pct: 19.37,
		band: "good",
		minimum_pct: 10,
		target_pct: 15,
		below_minimum: false,
		valid_until: "2026-12-16",
		approval: null,
		approved_by: null,
		approval_note: null,
		sent_on: null,
		won_on: null,
		lost_reason: null,
		load_order: null,
		load_number: null,
		notes: null,
		modified: "2026-12-28 10:00:00.000000",
		can_edit: true,
		url: "/vecto/quotes/Q-1191",
		lane_history: {
			days: 90,
			quotes: 0,
			won: 0,
			won_pct: null,
			currency: null,
			avg_sell: null,
			avg_buy: null,
			avg_margin_pct: null,
		},
		...over,
	}
}

describe("sellForMargin", () => {
	it("finds the linehaul sell for a margin, with fuel on the linehaul and the charges outside it", () => {
		// Board 63: buy total 1,931, fuel 16%, a $75 customer charge. A 15% margin needs a 2,271.76 sell total.
		const q = quote()
		const sell = sellForMargin(15, q)!
		const total = sell * 1.16 + 75
		expect(Math.round(((total - 1931) / total) * 10000) / 100).toBeCloseTo(15, 1)
	})
	it("gives nothing without a buy, or for 100% and above", () => {
		expect(sellForMargin(15, quote({ total_buy: 0 }))).toBeNull()
		expect(sellForMargin(100, quote())).toBeNull()
	})
})

describe("price sources", () => {
	it("a picked source fills the rates; one without a buy keeps the draft's", () => {
		expect(sourceRates(contract, { sell: null, buy: null })).toEqual({
			quoted_sell_rate: 2000,
			quoted_buy_rate: 1600,
			price_source: "Contract",
		})
		expect(sourceRates({ ...contract, buy: null }, { sell: 1, buy: 1555 })?.quoted_buy_rate).toBe(1555)
		expect(sourceRates(market, { sell: null, buy: null })).toBeNull()
	})
	it("the picked source stays picked only while its rates are the draft's", () => {
		const fields = { price_source: "Contract", quoted_sell_rate: 2000, quoted_buy_rate: "1600.00" }
		expect(pickedSource([contract, recent], fields)).toBe("Contract")
		expect(pickedSource([contract, recent], { ...fields, quoted_sell_rate: 1720 })).toBeNull()
		expect(pickedSource([contract, recent], { ...fields, price_source: "Entered" })).toBeNull()
	})
	it("shows sell and buy, or the side it has", () => {
		expect(sourceAmounts(contract, "USD")).toBe("$2,000.00 / $1,600.00")
		expect(sourceAmounts({ ...contract, sell: null }, "USD")).toBe("Buy $1,600.00")
		expect(sourceAmounts(market, "USD")).toBe("—")
	})
	it("compares money to the cent", () => {
		expect(sameMoney(2000, "2000.004")).toBe(true)
		expect(sameMoney(2000, 2000.01)).toBe(false)
		expect(sameMoney(null, null)).toBe(true)
	})
})

describe("margin bar and choices", () => {
	it("places a percent on the 0–30% bar, clamped", () => {
		expect(barPosition(15)).toBe(0.5)
		expect(barPosition(45)).toBe(1)
		expect(barPosition(-3)).toBe(0)
	})
	it("offers the target and three points either side, never below the minimum", () => {
		expect(marginChoices(10, 15)).toEqual([12, 15, 18])
		expect(marginChoices(14, 15)).toEqual([14, 15, 18])
	})
})

describe("list and header", () => {
	it("a status filter searches every quote", () => {
		const status = { field: "status", op: "Is", value: "Won" }
		expect(quoteSearchArgs("open", [status] as never)).toEqual({ view: "all", status: "Won" })
		expect(quoteSearchArgs("open", [])).toEqual({ view: "open" })
	})
	it("says where the quote is", () => {
		expect(stateLine(quote())).toBe("Draft · not sent · expires Wed 16 Dec if not sent")
		expect(
			stateLine(quote({ status: "Won", status_category: "Won", won_on: "2026-12-13", load_number: null })),
		).toBe("Won · won Sun 13 Dec · no load order yet")
		expect(stateLine(quote({ approval: "Pending" }))).toContain("waiting for approval")
	})
})

describe("quote draft and save", () => {
	it("sends only what changed, and every charge row when one changed", () => {
		const q = quote({
			accessorials: [
				{
					name: "r1",
					accessorial: "Driver Unload",
					description: null,
					quantity: 1,
					rate: 75,
					carrier_rate: 75,
					billable_to: "Both",
				},
			],
		})
		const original = quoteDraft(q)
		const draft = quoteDraft(q)
		draft.fields.quoted_sell_rate = 1720
		expect(quoteChanges(original, draft)).toEqual({ quoted_sell_rate: 1720 })
		draft.tables.accessorials.push(newCharge())
		const changes = quoteChanges(original, draft)
		expect(changes.accessorials).toHaveLength(2)
		expect((changes.accessorials as Record<string, unknown>[])[1]).toMatchObject({
			quantity: 1,
		})
	})
	it("Load Latest keeps only edits the other person didn't also make; a charge table is one value", () => {
		const saved = quote({
			accessorials: [
				{
					name: "c1",
					accessorial: "LUMP",
					accessorial_title: "Lumper",
					quantity: 1,
					rate: 75,
					carrier_rate: 75,
					billable_to: "Both",
					total: 75,
				},
			] as QuoteDetail["accessorials"],
		})
		const base = quoteDraft(saved)
		const mine = quoteDraft(saved)
		mine.fields.quoted_sell_rate = 2100
		mine.fields.notes = "mine"
		mine.tables.accessorials = [...mine.tables.accessorials, newCharge()]
		const latest = quoteDraft(saved)
		latest.fields.notes = "theirs"
		latest.fields.miles = 800
		latest.tables.accessorials = [] // they removed the saved charge
		const { draft, dropped } = rebase(base, mine, latest)
		expect(draft.fields.quoted_sell_rate).toBe(2100) // only mine: kept
		expect(draft.fields.notes).toBe("theirs") // both: theirs kept
		expect(draft.fields.miles).toBe(800)
		expect(draft.tables.accessorials).toEqual([]) // both changed the charges: theirs kept
		expect(dropped.sort()).toEqual(["accessorials", "notes"])
	})

	it("a new charge leaves Billable To empty, so the charge code's own side applies", () => {
		expect(newCharge().billable_to ?? "").toBe("")
	})

	it("sends a source picked again under its saved name, so the server checks the rates against it", () => {
		// Contract saved; the lane moved and Contract was picked again at the new lane's price.
		expect(withPick({ origin: "o2", quoted_sell_rate: 2100 }, "Contract", "Contract")).toEqual({
			origin: "o2",
			quoted_sell_rate: 2100,
			price_source: "Contract",
		})
		// Typed over afterwards: the draft is Entered, and the pick isn't sent.
		expect(withPick({ quoted_sell_rate: 2111 }, "Contract", "Entered")).toEqual({ quoted_sell_rate: 2111 })
		expect(withPick({ notes: "x" }, null, "Contract")).toEqual({ notes: "x" })
	})
	it("previews and commits with vecto.api.quote.save's `name` and `values`, one key for both", async () => {
		const save = createQuoteSave("Q-1191")
		await save.runPreview({ quoted_sell_rate: 1720 }, "m1")
		await save.confirm("m1")
		const calls = vi.mocked(post).mock.calls
		const key = (calls[0][1] as Record<string, unknown>).idempotency_key
		expect(key).toBeTruthy()
		expect(calls[0]).toEqual([
			"vecto.api.quote.save",
			{
				name: "Q-1191",
				values: { quoted_sell_rate: 1720 },
				modified: "m1",
				dry_run: true,
				idempotency_key: key,
			},
		])
		expect(calls[1][1]).toMatchObject({
			name: "Q-1191",
			values: { quoted_sell_rate: 1720 },
			dry_run: false,
			idempotency_key: key,
		})
	})

	it("shows the server's actions as buttons, the primary one last; the decision is Reject and Approve", () => {
		expect(actionButtons(["send", "mark_lost"])).toEqual(["mark_lost", "send"])
		expect(actionButtons(["request_approval", "mark_lost"])).toEqual(["mark_lost", "request_approval"])
		expect(actionButtons(["decide_approval", "mark_lost"])).toEqual(["mark_lost", "reject", "approve"])
		expect(actionButtons(["send", "mark_won", "mark_lost"])).toEqual(["mark_lost", "mark_won", "send"])
		expect(actionButtons(["create_load"])).toEqual(["create_load"])
		expect(actionButtons(undefined)).toEqual([])
	})

	it("each action names its tool, and only Reject and Mark Lost need a reason", () => {
		const q = quote()
		const needs = Object.fromEntries(
			Object.entries(QUOTE_ACTIONS).map(([a, spec]) => [a, spec(q).needs ?? null]),
		)
		expect(needs).toEqual({
			send: null,
			request_approval: "optional",
			approve: "optional",
			reject: "required",
			mark_won: null,
			mark_lost: "required",
			create_load: null,
		})
		expect(QUOTE_ACTIONS.mark_lost(q).noteArg).toBe("reason")
		expect(QUOTE_ACTIONS.approve(q).method).toBe(QUOTE_ACTIONS.reject(q).method)
	})
})
