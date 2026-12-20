import { describe, expect, it, vi } from "vitest"
import { ApiError } from "./api"
import { createStatusChange } from "./statusChange"

const preview = { ok: true, dry_run: true, from_status: "Draft", to_status: "Quoting" }

describe("createStatusChange", () => {
	it("previews with dry_run, then commits once with one key", async () => {
		const send = vi
			.fn()
			.mockResolvedValueOnce(preview)
			.mockResolvedValueOnce({ ...preview, dry_run: false })
		const flow = createStatusChange("L-1", send)
		await flow.runPreview("Quoting")
		expect(flow.state.step).toBe("preview")
		expect(send.mock.calls[0][1]).toMatchObject({ load: "L-1", to_status: "Quoting", dry_run: true })

		const first = flow.confirm("Quoting")
		const second = flow.confirm("Quoting") // double click while the first is in flight
		await Promise.all([first, second])
		expect(send).toHaveBeenCalledTimes(2)
		expect(send.mock.calls[1][1]).toMatchObject({ dry_run: false, idempotency_key: flow.state.key })
		expect(flow.state.step).toBe("done")
	})

	it("sends the compliance override reason with the preview and the commit", async () => {
		const send = vi.fn().mockResolvedValue(preview)
		const flow = createStatusChange("L-1", send)
		await flow.runPreview("Dispatched", undefined, "m1", "Renewal sent")
		await flow.confirm("Dispatched", undefined, "m1", "Renewal sent")
		expect(send.mock.calls.map((c) => [c[1].dry_run, c[1].override_reason])).toEqual([
			[true, "Renewal sent"],
			[false, "Renewal sent"],
		])
	})

	it("keeps the same key when a failed commit is retried", async () => {
		const failure = new ApiError([{ code: "NETWORK", message: "offline" }])
		const send = vi
			.fn()
			.mockResolvedValueOnce(preview)
			.mockRejectedValueOnce(failure)
			.mockResolvedValueOnce(preview)
		const flow = createStatusChange("L-1", send)
		await flow.runPreview("Quoting")
		await flow.confirm("Quoting")
		expect(flow.state.error).toBe(failure)
		await flow.confirm("Quoting")
		expect(send.mock.calls[1][1].idempotency_key).toBe(send.mock.calls[2][1].idempotency_key)
		expect(flow.state.step).toBe("done")
	})

	it("won't commit without a preview", async () => {
		const send = vi.fn()
		const flow = createStatusChange("L-1", send)
		await flow.confirm("Quoting")
		expect(send).not.toHaveBeenCalled()
	})

	it("goes back to choosing with the message when someone changed the load first", async () => {
		const send = vi
			.fn()
			.mockRejectedValueOnce(
				new ApiError([
					{ code: "LOAD_CHANGED", message: "L-1 was changed by someone else. It is now Tendered." },
				]),
			)
		const flow = createStatusChange("L-1", send)
		await flow.runPreview("Quoting", undefined, "m1")
		expect(send.mock.calls[0][1]).toMatchObject({ modified: "m1" })
		expect(flow.state.step).toBe("choose")
		expect(flow.state.conflict).toContain("now Tendered")
		expect(flow.state.error).toBeNull()
	})
})
