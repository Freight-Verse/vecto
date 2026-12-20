import { describe, expect, it } from "vitest"
import { ApiError } from "./api"
import {
	canOverrideCompliance,
	gateError,
	needsOverride,
	refusalNotice,
	resultNotice,
} from "./complianceGate"

const review = {
	code: "COMPLIANCE_REVIEW",
	message: "Lone Star Haulers needs a compliance review: FMCSA couldn't be checked: no answer.",
	hint: "The tender was sent without an override reason: cancel it and tender again with one.",
	reasons: [{ code: "REGISTRY_UNCHECKED", message: "FMCSA couldn't be checked: no answer." }],
}

describe("complianceGate", () => {
	it("finds the gate's refusal among other errors", () => {
		const error = new ApiError([{ code: "TENDER_EXISTS", message: "x" }, review])
		expect(gateError(error)?.code).toBe("COMPLIANCE_REVIEW")
		expect(needsOverride(error)).toBe(true)
		expect(gateError(new ApiError([{ code: "LOAD_CHANGED", message: "x" }]))).toBeNull()
		expect(needsOverride(null)).toBe(false)
	})

	it("lets Carrier Managers and TMS Admins override, not Dispatchers", () => {
		expect(canOverrideCompliance(["Dispatcher", "Carrier Manager"])).toBe(true)
		expect(canOverrideCompliance(["TMS Admin"])).toBe(true)
		expect(canOverrideCompliance(["Dispatcher"])).toBe(false)
		expect(canOverrideCompliance(undefined)).toBe(false)
	})

	it("a review lists its reasons and says what to do, by who is asking and where", () => {
		const manager = refusalNotice(review, { canOverride: true, field: true })
		expect(manager).toMatchObject({ tone: "warning", lines: ["FMCSA couldn't be checked: no answer."] })
		expect(manager.next).toContain("Add an override reason")
		expect(refusalNotice(review, { canOverride: false, field: true }).next).toContain(
			"Only a Carrier Manager or TMS Admin",
		)
		expect(refusalNotice(review).next).toBe(review.hint) // accept: no field, the server's hint
	})

	it("a block can't be overridden", () => {
		const notice = refusalNotice(
			{ code: "CARRIER_BLOCKED", message: "Mesa Freight can't be tendered: Out of service.", hint: null },
			{ canOverride: true, field: true },
		)
		expect(notice.tone).toBe("danger")
		expect(notice.lines[0]).toContain("no one can override")
		expect(notice.next).toBe("Choose another carrier.")
	})

	it("an allowed write shows the check it ran, a reused one, or the out-of-date warning", () => {
		const check = {
			at: "t",
			reused: false,
			ran_now: true,
			result: "Found" as const,
			message: "FMCSA check: ok.",
		}
		expect(resultNotice({ compliance_check: check })).toMatchObject({
			tone: "neutral",
			title: "Registry Checked Just Now",
			lines: ["FMCSA check: ok."],
		})
		expect(resultNotice({ compliance_check: { ...check, reused: true } })?.title).toBe(
			"Recent Registry Check Reused",
		)
		expect(
			resultNotice({
				compliance_check: null,
				warnings: [{ code: "REGISTRY_OUT_OF_DATE", message: "Old check.", hint: "Check FMCSA." }],
			}),
		).toMatchObject({ tone: "warning", title: "Old check.", next: "Check FMCSA." })
		expect(resultNotice({ ok: true })).toBeNull()
		expect(resultNotice(null)).toBeNull()
	})
})
