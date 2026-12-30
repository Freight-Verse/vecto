import { afterEach, describe, expect, it, vi } from "vitest"
import { ApiError, get, parseFrappeError, post } from "./api"

const serverMessages = (message: string) => JSON.stringify([JSON.stringify({ message })])

describe("parseFrappeError", () => {
	it("reads Vecto's CODE: message (hint) from read tools", () => {
		const errors = parseFrappeError(
			{
				exc_type: "ValidationError",
				_server_messages: serverMessages("UNKNOWN_CATEGORY: Unknown status category X (Use one of: Draft)"),
			},
			417,
		)
		expect(errors).toEqual([
			{ code: "UNKNOWN_CATEGORY", message: "Unknown status category X", hint: "Use one of: Draft" },
		])
	})

	it("falls back to the exception type and strips HTML", () => {
		const errors = parseFrappeError(
			{ exc_type: "PermissionError", _server_messages: serverMessages("<b>Not permitted</b>") },
			403,
		)
		expect(errors).toEqual([{ code: "PermissionError", message: "Not permitted", hint: null }])
	})

	it("has a message even for an empty body", () => {
		expect(parseFrappeError({}, 403)[0].message).toMatch(/permission/)
	})
})

describe("get and post", () => {
	afterEach(() => vi.unstubAllGlobals())

	it("sends reads as GET with JSON-encoded non-string args, skipping empty ones", async () => {
		const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ message: { items: [] } }) })
		vi.stubGlobal("fetch", fetchMock)
		await get("vecto.api.load.search", { query: "L-1", limit: 25, cursor: null, status_category: "" })
		const [url, init] = fetchMock.mock.calls[0]
		expect(init.method).toBe("GET")
		expect(url).toBe("/api/method/vecto.api.load.search?query=L-1&limit=25")
	})

	it("marks reads and writes from Vecto's screens for the audit (source app)", async () => {
		const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ message: { ok: true } }) })
		vi.stubGlobal("fetch", fetchMock)
		vi.stubGlobal("window", { csrf_token: "t" })
		await get("vecto.api.load.search", {})
		await post("vecto.api.load.transition", { dry_run: true })
		for (const [, init] of fetchMock.mock.calls)
			expect((init as RequestInit).headers).toMatchObject({ "X-Vecto-Source": "app" })
		vi.unstubAllGlobals()
	})

	it("turns {ok: false, errors} into an ApiError", async () => {
		const errors = [{ code: "CATEGORY_GUARD", message: "Not allowed", hint: "Follow the order" }]
		vi.stubGlobal(
			"fetch",
			vi.fn().mockResolvedValue({ ok: true, json: async () => ({ message: { ok: false, errors } }) }),
		)
		vi.stubGlobal("window", { csrf_token: "t" })
		// The whole answer rides along, so a batch's preview can still list its skips.
		await expect(post("vecto.api.load.transition", {})).rejects.toEqual(
			new ApiError(errors, { ok: false, errors }),
		)
	})
})
