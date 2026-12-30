import { describe, expect, it } from "vitest"
import {
	ediSearchArgs,
	ediTone,
	failedRef,
	linesFor,
	parseView,
	partnerDraft,
	partnerValues,
	recordOf,
	respondArgs,
	respondText,
	segments,
	statusLine,
	type EdiPartner,
} from "./edi"

const RAW =
	"ISA*00*          *00*          *ZZ*NORTHGATEFDS   *ZZ*YOURCOLOG      *261214*0812*U*00401*000004471*0*P*>~" +
	"GS*SM*NORTHGATEFDS*YOURCOLOG*20261214*0812*4471*X*004010~ST*204*0001~B2**YCLG**SO-0231**PP~B2A*00~" +
	"S5*1*LD*120000*L*66*PL~G62*37*20261221*Y*0600~N1*SH*NORTHGATE FOODS DC~N4*CHICAGO*IL*60609~" +
	"S5*2*UL*40000*L*22*PL~G62*53*20261222*Y*0800~N1*CN*FRESH MART 12~N4*MEMPHIS*TN*3811~" +
	"AT8*G*L*120000*66~SE*12*0001~GE*1*4471~IEA*1*000004471~"

describe("segments", () => {
	it("splits on the ISA's own terminator and keeps it", () => {
		const lines = segments(RAW)
		expect(lines[0].startsWith("ISA*")).toBe(true)
		expect(lines[2]).toBe("ST*204*0001~")
		expect(lines.at(-1)).toBe("IEA*1*000004471~")
	})
	it("reads another terminator from ISA", () => {
		const other = RAW.replace(/~/g, "\n")
		expect(segments(other)[1].startsWith("GS*")).toBe(true)
	})
	it("is empty without X12", () => expect(segments(null)).toEqual([]))
})

describe("linesFor", () => {
	const lines = segments(RAW)
	const tag = (i: number) => lines[i].split("*")[0]
	it("marks a stop's S5", () => {
		const [i] = linesFor("S5 2", lines)
		expect(lines[i]).toMatch(/^S5\*2\*/)
	})
	it("marks a tag after the stop it names", () => {
		const [i] = linesFor("AT8 at S5 2", lines)
		expect(tag(i)).toBe("AT8")
	})
	it("marks each tag of a combined reference, and ISA06 as ISA", () => {
		expect(linesFor("N1/N4", lines).map(tag)).toEqual(["N1", "N4"])
		expect(linesFor("ISA06", lines).map(tag)).toEqual(["ISA"])
	})
	it("reads the separator the interchange declares", () => {
		// ISA is fixed width: swap "*" for "|" in every segment.
		const piped = segments(RAW.replace(/\*/g, "|"))
		const at = (ref: string) => linesFor(ref, piped).map((i) => piped[i])
		expect(at("S5 2")).toEqual(["S5|2|UL|40000|L|22|PL~"])
		expect(at("N4 at S5 2")).toEqual(["N4|MEMPHIS|TN|3811~"])
	})
	it("stays inside the message's own set, the envelope excepted", () => {
		// Two 204s in one interchange: the second one's B2 and stop 1 are its own.
		const two = RAW.replace(
			"GE*1*4471~",
			"ST*204*0002~B2**YCLG**SO-0232**PP~S5*1*LD*1000*L*1*PL~N4*DALLAS*TX*75212~SE*4*0002~GE*2*4471~",
		)
		const lines = segments(two)
		const at = (ref: string, value?: string) =>
			linesFor(ref, lines, { st: "0002", value }).map((i) => lines[i])
		expect(at("B2")).toEqual(["B2**YCLG**SO-0232**PP~"])
		expect(at("S5 1")).toEqual(["S5*1*LD*1000*L*1*PL~"])
		expect(at("ISA06")[0].startsWith("ISA*")).toBe(true)
	})
	it("finds the set within the message's own functional group", () => {
		// A second group reuses ST 0001.
		const two = RAW.replace(
			"IEA*1*",
			"GS*SM*NORTHGATEFDS*YOURCOLOG*20261214*0813*4472*X*004010~ST*204*0001~B2**YCLG**SO-0299**PP~SE*3*0001~GE*1*4472~IEA*2*",
		)
		const lines = segments(two)
		const [i] = linesFor("B2", lines, { gs: "4472", st: "0001" })
		expect(lines[i]).toBe("B2**YCLG**SO-0299**PP~")
	})
	it("keeps the last element when a newline ends each segment", () => {
		const two = RAW.replace("GE*1*4471~", "ST*204*0002~B2**YCLG**SO-0232**PP~SE*3*0002~GE*2*4471~").replace(
			/~/g,
			"\n",
		)
		const lines = segments(two)
		const [i] = linesFor("B2", lines, { st: "0002" })
		expect(lines[i]).toBe("B2**YCLG**SO-0232**PP\n")
	})
	it("marks a stop's S5 when the stop lacks the segment", () => {
		const lines = segments(RAW.replace("N4*CHICAGO*IL*60609~", ""))
		const [i] = linesFor("N4 at S5 1", lines)
		expect(lines[i]).toMatch(/^S5\*1\*/)
	})
	it("prefers the line that holds the field's value", () => {
		const refs = segments(RAW.replace("B2A*00~", "B2A*00~L11*BOL-1*BM~L11*NG-77120*PO~"))
		const [i] = linesFor("L11", refs, { value: "NG-77120" })
		expect(refs[i]).toBe("L11*NG-77120*PO~")
	})
	it("marks nothing for no reference or an unknown stop", () => {
		expect(linesFor("", lines)).toEqual([])
		expect(linesFor("S5 9", lines)).toEqual([])
	})
})

describe("failedRef", () => {
	it("names the segment of the first failed check", () => {
		const checks = [
			{ name: "envelope", ok: true, text: "ISA 5103 is new" },
			{ name: "addresses", ok: false, text: 'Stop 2: N4 ZIP "4320" isn\'t a valid ZIP.' },
		]
		expect(failedRef(checks)).toBe("N4 at S5 2")
		expect(linesFor(failedRef(checks), segments(RAW)).map((i) => segments(RAW)[i])).toEqual([
			"N4*MEMPHIS*TN*3811~",
		])
	})
	it("is nothing when every check passed or none names a stop", () => {
		expect(failedRef([{ name: "required", ok: false, text: "The tender needs a pickup." }])).toBeNull()
	})
})

describe("list", () => {
	it("sends the view and complete conditions only", () => {
		expect(
			ediSearchArgs("in", [
				{ field: "status", op: "Is", value: "Error" },
				{ field: "partner", op: "Is", value: "" },
			]),
		).toEqual({ view: "in", status: "Error" })
	})
	it("reads an unknown view as Needs Attention", () => {
		expect(parseView("out")).toBe("out")
		expect(parseView("nope")).toBe("attention")
	})
	it("names the load once there is one, else the order", () => {
		expect(recordOf({ load_number: "L-00012", shipment_number: "SO-0231" })).toBe("L-00012")
		expect(recordOf({ load_number: null, shipment_number: null })).toBe("—")
	})
	it("tones by the fixed protocol state", () => {
		expect(ediTone({ status: "Error" })).toBe("danger")
		expect(ediTone({ status: "Acknowledged" })).toBe("success")
		expect(ediTone({ status: "Needs Response" })).toBe("warning")
	})
	it("says when the 990 is due", () => {
		expect(
			statusLine({
				status: "Needs Response",
				due_at: "2026-12-14 10:12:00",
				direction: "In",
				x12_set: "204",
			}),
		).toContain("990 due")
	})
})

describe("respond", () => {
	const m = { name: "m1", modified: "2026-12-14 08:12:00" }
	it("accepts without a reason", () => {
		expect(respondArgs(m, true, "ignored")).toEqual({ name: "m1", modified: m.modified, accept: true })
	})
	it("says a test tender's 990 changes no order", () => {
		expect(respondText(true, false, null)).not.toContain("cancels")
		expect(respondText(true, true, null)).toContain("no Shipment Order")
		expect(respondText(false, false, "SO-2330")).toContain("cancels Shipment Order SO-2330")
	})
	it("declines with the trimmed reason", () => {
		expect(respondArgs(m, false, "  No capacity ")).toMatchObject({ accept: false, reason: "No capacity" })
	})
})

describe("partners", () => {
	const saved: EdiPartner = {
		name: "p1",
		partner_name: "Northgate Foods",
		shipper: "s1",
		shipper_name: "Northgate Foods",
		is_active: 1,
		usage: "Production",
		isa_qualifier: "ZZ",
		isa_id: "NORTHGATEFDS",
		gs_id: "NORTHGATEFDS",
		receives_204: 1,
		sends_990: 1,
		sends_214: 1,
		sends_210: 0,
		default_equipment: null,
		respond_within_hours: 2,
		notes: null,
		documents: ["204 in", "990 out", "214 out"],
		modified: "2026-12-14 08:00:00",
	}
	it("sends every value for a new partner, Active off included", () => {
		const d = { ...partnerDraft(null), partner_name: "X", isa_id: "xid", is_active: false }
		const v = partnerValues(null, d)
		expect(v).toMatchObject({ partner_name: "X", isa_id: "XID", is_active: 0, sends_210: 1 })
		expect(Object.keys(v)).toHaveLength(14)
	})
	it("sends only what changed on a saved partner", () => {
		const d = partnerDraft(saved)
		expect(partnerValues(saved, d)).toEqual({})
		d.sends_210 = true
		d.usage = "Test"
		expect(partnerValues(saved, d)).toEqual({ sends_210: 1, usage: "Test" })
	})
})
