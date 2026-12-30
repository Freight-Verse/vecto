// @vitest-environment happy-dom
import { describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"

// Stand-ins: Frappe UI, the router and the API, so the page mounts on its own.
vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	return {
		Button: dc({
			props: { label: String },
			emits: ["click"],
			setup:
				(p, { attrs, emit }) =>
				() =>
					h("button", { ...attrs, onClick: () => emit("click") }, p.label),
		}),
	}
})
vi.mock("vue-router", async () => {
	const { defineComponent: dc, h } = await import("vue")
	return {
		RouterLink: dc({
			props: { to: [String, Object] },
			setup:
				(p, { slots }) =>
				() =>
					h("a", { "data-to": JSON.stringify(p.to) }, slots.default?.()),
		}),
		useRouter: () => ({ currentRoute: { value: { path: "/ai-audit-log/A-00002" } } }),
	}
})
vi.mock("@/recordTitle", () => ({ useRecordTitle: vi.fn() }))
const get = vi.fn()
vi.mock("@/api", async (orig) => ({ ...(await orig<object>()), get: (...a: unknown[]) => get(...a) }))

import AiAuditEntry from "./AiAuditEntry.vue"
import { ApiError } from "@/api"
import type { AuditEntry, AuditRow } from "@/modules/aiAudit"

function row(over: Partial<AuditRow>): AuditRow {
	return {
		name: "c1",
		audit_number: "A-00001",
		time: "2026-12-30 10:42:08+00:00",
		mode: "Preview",
		read_only: false,
		replayed: false,
		dry_run: true,
		tool: "vecto_load_transition",
		method: "vecto.api.load.transition",
		source: "app",
		user: "a@example.com",
		user_name: "Anupam V.",
		status: "Success",
		error_code: null,
		result: "OK",
		record: { doctype: "Load Order", name: "u1", title: "L-00042" },
		result_count: null,
		duration_ms: 142,
		has_key: true,
		url: "/vecto/ai-audit-log/A-00001",
		...over,
	}
}
function entry(over: Partial<AuditEntry> = {}): AuditEntry {
	const preview = row({})
	const commit = row({
		name: "c2",
		audit_number: "A-00002",
		mode: "Confirmed",
		dry_run: false,
		duration_ms: 186,
	})
	return {
		...commit,
		outcome: "OK",
		args: { load: "L-00042", to_status: "Covered", idempotency_key: "***" },
		result: { ok: true, dry_run: false },
		changes: [{ doctype: "Load Order", name: "u1", field: "status", from: "Covering", to: "Covered" }],
		changes_omitted: 0,
		chain: [preview, commit],
		chain_total: 2,
		...over,
	}
}
const mountPage = (entryRef = "A-00002") =>
	mount(AiAuditEntry, { props: { entryRef }, global: { stubs: { Teleport: true } } })

describe("AI Audit Log entry", () => {
	it("shows the outcome, What Changed and the chain, linking the other calls", async () => {
		get.mockResolvedValueOnce(entry())
		const w = mountPage()
		await flushPromises()
		expect(get).toHaveBeenCalledWith("vecto.api.tool_audit.get", { ref: "A-00002" })
		expect(w.find('[data-part="vecto.audit.entry.summary"]').text()).toContain("Confirmed · OK")
		const changes = w.find('[data-part="vecto.audit.entry.changes"]')
		expect(changes.text()).toContain("Load Order L-00042 · from the confirmed call")
		expect(changes.findAll("tbody tr").map((tr) => tr.findAll("td").map((td) => td.text()))).toEqual([
			["Status", "Covering", "Covered"],
		])
		const chain = w.find('[data-part="vecto.audit.entry.chain"]')
		const links = chain.findAll("a")
		expect(links).toHaveLength(1) // the entry itself isn't a link
		expect(JSON.parse(links[0].attributes("data-to")!)).toEqual({
			name: "ai-audit-entry",
			params: { entryRef: "A-00001" },
		})
		expect(chain.find('[aria-current="page"]').exists()).toBe(true)
		expect(chain.text()).toContain("A-00002 · dry_run: false · saved")
		expect(w.find('[data-part="vecto.audit.entry.args"]').text()).toContain('"to_status": "Covered"')
		const record = w.find('[data-part="vecto.audit.entry.record"]')
		expect(JSON.parse(record.find("a").attributes("data-to")!)).toBe("/loads/L-00042")
	})

	it("says a read changed nothing and that a call without a key stands alone", async () => {
		get.mockResolvedValueOnce(
			entry({ mode: "Read", dry_run: false, has_key: false, changes: [], chain: [row({ mode: "Read" })] }),
		)
		const w = mountPage()
		await flushPromises()
		expect(w.find('[data-part="vecto.audit.entry.changes"]').text()).toContain(
			"Nothing changed: this call only read data.",
		)
		expect(w.find('[data-part="vecto.audit.entry.chain"]').text()).toContain(
			"This call had no idempotency key, so it stands alone.",
		)
	})

	it("offers Retry after a failed read, and Retry reads the entry again", async () => {
		get.mockRejectedValueOnce(new ApiError([{ code: "ERROR", message: "Gateway timeout" }], undefined, 504))
		get.mockResolvedValueOnce(entry())
		const w = mountPage()
		await flushPromises()
		expect(w.text()).toContain("Gateway timeout")
		await w.find('[data-part="vecto.audit.entry.retry"]').trigger("click")
		await flushPromises()
		expect(get).toHaveBeenCalledTimes(2)
		expect(w.find('[data-part="vecto.audit.entry.changes"]').exists()).toBe(true)
	})

	it("drops a slow read for the entry opened before", async () => {
		let first!: (v: AuditEntry) => void
		get.mockReturnValueOnce(new Promise((resolve) => (first = resolve)))
		get.mockResolvedValueOnce(entry({ audit_number: "A-00009", name: "c9" }))
		const w = mountPage("A-00002")
		await w.setProps({ entryRef: "A-00009" })
		await flushPromises()
		first(entry())
		await flushPromises()
		expect(w.find('[data-part="vecto.audit.entry.record"]').text()).toContain("A-00009")
	})
})
