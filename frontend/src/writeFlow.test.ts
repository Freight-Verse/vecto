import { describe, expect, it, vi } from "vitest"
import { createWriteFlow } from "@/writeFlow"

describe("createWriteFlow", () => {
	it("previews with dry_run, then commits once with one key", async () => {
		const send = vi.fn().mockResolvedValue({ ok: true, preview: { changes: [] } })
		const flow = createWriteFlow("vecto.api.tender.create", send)
		await flow.runPreview({ load: "L-1", offered_rate: 100 })
		expect(send).toHaveBeenLastCalledWith("vecto.api.tender.create", {
			load: "L-1",
			offered_rate: 100,
			dry_run: true,
		})
		expect(flow.state.step).toBe("preview")
		const key = flow.state.key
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

	it("keeps the key for a retry after a failed commit, and drops it on Back", async () => {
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
		await flow.confirm()
		expect(send.mock.calls[2][1].idempotency_key).toBe(key)
		flow.back()
		expect(flow.state.key).toBe("")
	})

	it("after a lost answer, a new preview of the same values (Back, or the dialog opened again) reuses the key", async () => {
		const send = vi
			.fn()
			.mockResolvedValueOnce({ ok: true })
			.mockRejectedValueOnce(new TypeError("Failed to fetch")) // written, but the answer never came
			.mockResolvedValue({ ok: true })
		const flow = createWriteFlow("vecto.api.charge.add", send)
		await flow.runPreview({ load: "L-9", amount: 150 })
		const key = flow.state.key
		await flow.confirm()
		flow.back()
		await flow.runPreview({ load: "L-9", amount: 150 })
		expect(flow.state.key).toBe(key)
		const again = createWriteFlow("vecto.api.charge.add", send) // the dialog opened again
		await again.runPreview({ load: "L-9", amount: 150 })
		expect(again.state.key).toBe(key)
		await again.confirm() // answers: the key is released
		const later = createWriteFlow("vecto.api.charge.add", send)
		await later.runPreview({ load: "L-9", amount: 150 })
		expect(later.state.key).not.toBe(key)
	})

	it("a refusal wrote nothing: the next preview gets a new key", async () => {
		const { ApiError } = await import("@/api")
		const send = vi
			.fn()
			.mockResolvedValueOnce({ ok: true })
			.mockRejectedValueOnce(new ApiError([{ code: "X", message: "no" }]))
			.mockResolvedValue({ ok: true })
		const flow = createWriteFlow("vecto.api.charge.add", send)
		await flow.runPreview({ load: "L-10" })
		const key = flow.state.key
		await flow.confirm()
		flow.back()
		await flow.runPreview({ load: "L-10" })
		expect(flow.state.key).not.toBe(key)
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
