import { describe, expect, it, vi } from "vitest"
import { createWriteFlow } from "@/writeFlow"

describe("createWriteFlow", () => {
	it("previews with dry_run, then commits once with the preview's key", async () => {
		const send = vi.fn().mockResolvedValue({ ok: true, preview: { changes: [] } })
		const flow = createWriteFlow("vecto.api.tender.create", send)
		await flow.runPreview({ load: "L-1", offered_rate: 100 })
		const key = flow.state.key
		expect(key).toBeTruthy()
		// The preview carries the key its confirm uses, so the audit links them (brief 0048).
		expect(send).toHaveBeenLastCalledWith("vecto.api.tender.create", {
			load: "L-1",
			offered_rate: 100,
			dry_run: true,
			idempotency_key: key,
		})
		expect(flow.state.step).toBe("preview")
		await Promise.all([flow.confirm(), flow.confirm()]) // a double click
		expect(send).toHaveBeenCalledTimes(2)
		expect(send).toHaveBeenLastCalledWith("vecto.api.tender.create", {
			load: "L-1",
			offered_rate: 100,
			dry_run: false,
			idempotency_key: key,
		})
		expect(flow.state.step).toBe("done")
	})

	it("keeps the key for a retry after a failed commit, and through Back while the outcome is unknown", async () => {
		const send = vi
			.fn()
			.mockResolvedValueOnce({ ok: true })
			.mockRejectedValueOnce(new Error("lost"))
			.mockResolvedValue({ ok: true })
		const flow = createWriteFlow("m", send)
		await flow.runPreview({})
		const key = flow.state.key
		await flow.confirm()
		expect(flow.state.error).toBeTruthy()
		flow.back()
		expect(flow.state.key).toBe(key) // a new preview, even of changed values, keeps it: the server sorts it out
		await flow.runPreview({ changed: true })
		await flow.confirm()
		expect(send.mock.calls[3][1]).toMatchObject({ changed: true, idempotency_key: key })
		expect(flow.state.step).toBe("done")
		flow.back()
		expect(flow.state.key).toBe("") // answered: the next change gets its own key
	})

	it("a refusal wrote nothing: Back and the next preview get a new key", async () => {
		const { ApiError } = await import("@/api")
		const send = vi
			.fn()
			.mockResolvedValueOnce({ ok: true })
			.mockRejectedValueOnce(new ApiError([{ code: "X", message: "no" }], { ok: false }))
			.mockResolvedValue({ ok: true })
		const flow = createWriteFlow("vecto.api.charge.add", send)
		await flow.runPreview({ load: "L-10" })
		const key = flow.state.key
		await flow.confirm()
		flow.back()
		await flow.runPreview({ load: "L-10" })
		expect(flow.state.key).not.toBe(key)
	})

	it("a gateway error is no refusal: the key stays, and the message says it may have been saved", async () => {
		const { ApiError } = await import("@/api")
		const send = vi
			.fn()
			.mockResolvedValueOnce({ ok: true })
			.mockRejectedValueOnce(new ApiError([{ code: "HTTP_504", message: "Gateway Timeout" }], undefined, 504))
			.mockResolvedValue({ ok: true })
		const flow = createWriteFlow("vecto.api.charge.add", send)
		await flow.runPreview({ load: "L-11" })
		const key = flow.state.key
		await flow.confirm()
		expect(flow.state.uncertain).toBe(true)
		expect(flow.state.error?.errors[0]).toMatchObject({ code: "OUTCOME_UNKNOWN", hint: "Gateway Timeout" })
		expect(flow.state.error?.errors[0].message).toContain("may have been saved")
		flow.back()
		await flow.runPreview({ load: "L-11" })
		expect(flow.state.key).toBe(key)
	})

	it("Frappe refusing the request (4xx) wrote nothing: a new key", async () => {
		const { ApiError } = await import("@/api")
		const send = vi
			.fn()
			.mockResolvedValueOnce({ ok: true })
			.mockRejectedValueOnce(new ApiError([{ code: "ValidationError", message: "no" }], undefined, 417))
			.mockResolvedValue({ ok: true })
		const flow = createWriteFlow("vecto.api.charge.add", send)
		await flow.runPreview({ load: "L-12" })
		const key = flow.state.key
		await flow.confirm()
		expect(flow.state.uncertain).toBe(false)
		flow.back()
		await flow.runPreview({ load: "L-12" })
		expect(flow.state.key).not.toBe(key)
	})

	it("a retry refused before the tool (403) leaves the outcome unknown and keeps the key", async () => {
		const { ApiError } = await import("@/api")
		const send = vi
			.fn()
			.mockResolvedValueOnce({ ok: true })
			.mockRejectedValueOnce(new ApiError([{ code: "HTTP_504", message: "Gateway Timeout" }], undefined, 504))
			.mockRejectedValueOnce(new ApiError([{ code: "PermissionError", message: "Log in" }], undefined, 403))
			.mockResolvedValue({ ok: true })
		const flow = createWriteFlow("vecto.api.charge.add", send)
		await flow.runPreview({ load: "L-14" })
		const key = flow.state.key
		await flow.confirm()
		await flow.confirm()
		expect(flow.state.uncertain).toBe(true)
		flow.back()
		await flow.runPreview({ load: "L-14" })
		expect(flow.state.key).toBe(key)
	})

	it("an unreadable answer shows in the error box (an ApiError's list)", async () => {
		const send = vi.fn().mockRejectedValueOnce(new Error("Unreadable answer from the server (HTTP 200)"))
		const flow = createWriteFlow("m3", send)
		await flow.runPreview({})
		expect(flow.state.error?.errors[0].message).toContain("Unreadable")
		send.mockResolvedValueOnce({ ok: true }).mockRejectedValueOnce(new Error("Unreadable answer (HTTP 200)"))
		await flow.runPreview({})
		await flow.confirm()
		expect(flow.state.error?.errors[0]).toMatchObject({ code: "OUTCOME_UNKNOWN" })
	})

	it("an answer that isn't a write result is no preview, and no finished write", async () => {
		const send = vi.fn().mockResolvedValueOnce(undefined)
		const flow = createWriteFlow("m2", send)
		await flow.runPreview({})
		expect(flow.state.step).toBe("input")
		expect(flow.state.error).toBeTruthy()
		send.mockResolvedValueOnce({ ok: true }).mockResolvedValueOnce({})
		await flow.runPreview({})
		await flow.confirm()
		expect(flow.state.step).toBe("preview")
		expect(flow.state.error).toBeTruthy()
	})
})
