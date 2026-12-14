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
})
