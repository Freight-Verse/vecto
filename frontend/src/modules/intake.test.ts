// @vitest-environment happy-dom
// Intake (brief 0046 part 3, board 31): the list, the panel's states (reading off, read, needs review, done), what
// Confirm sends, a stale answer and a live refresh while someone edits.
import { beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { createMemoryHistory, createRouter } from "vue-router"
import {
	changeLabel,
	changedFields,
	confirmBlocker,
	confirmLabel,
	confirmValues,
	draftFrom,
	fieldRows,
	fileKind,
	fileSummary,
	holdRefresh,
	keepSelection,
	notThisLabel,
	packetRows,
	searchArgs,
	targetLabel,
	typeLabel,
	type IntakeDetail,
	type IntakeItem,
	type IntakePage,
} from "./intake"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const input = dc({
		props: { modelValue: [String, Number, Boolean], ariaLabel: String },
		emits: ["update:modelValue"],
		setup:
			(p, { emit, attrs }) =>
			() =>
				h("input", {
					"aria-label": (attrs["aria-label"] as string) ?? p.ariaLabel,
					value: p.modelValue,
					onInput: (e: Event) => emit("update:modelValue", (e.target as HTMLInputElement).value),
				}),
	})
	const slot = dc({
		setup:
			(_p, { slots }) =>
			() =>
				h("div", slots.default?.({ openFileSelector: () => {} })),
	})
	return {
		Button: dc({
			props: { label: String, disabled: Boolean },
			emits: ["click"],
			setup:
				(p, { emit, slots }) =>
				() =>
					h("button", { disabled: p.disabled, onClick: () => emit("click") }, [p.label, slots.icon?.()]),
		}),
		TextInput: input,
		Select: input,
		TabButtons: input,
		DatePicker: input,
		Dropdown: slot,
		FileUploader: slot,
		toast: { success: vi.fn(), error: vi.fn() },
	}
})

const live: { run?: () => void; busy?: () => boolean } = {}
vi.mock("@/realtime", () => ({
	useLive: (run: () => void, options: () => { busy?: () => boolean } | null) => {
		live.run = run
		live.busy = options()?.busy
		return { stale: { value: false }, held: { value: 0 }, notify: () => {}, flush: () => {} }
	},
}))

vi.mock("@/api", async (orig) => ({ ...(await orig<typeof import("@/api")>()), get: vi.fn() }))
const { get } = await import("@/api")

const TYPE_FIELDS = {
	POD: [
		{ key: "load_number", label: "Load Number" },
		{ key: "seal", label: "Seal" },
	],
	"Rate Confirmation": [{ key: "load_number", label: "Load Number" }],
	"Quote Request": [{ key: "origin", label: "Origin" }],
	"Carrier Packet": [{ key: "mc_number", label: "MC Number" }],
	Other: [],
}

function item(over: Partial<IntakeItem> = {}): IntakeItem {
	return {
		name: "i1",
		subject: "POD L-00042 Acme 214",
		source: "Email",
		state: "Matched",
		document_type: "POD",
		from_address: "dispatch@ridgeline.example",
		received_at: "2026-12-30 10:14:00",
		file_count: 1,
		match: { doctype: "Load Order", name: "lo1", title: "L-00042", url: "/vecto/loads/L-00042" },
		match_reason: "Matched L-00042: load number L-00042 in the subject.",
		result: null,
		modified: "2026-12-30 10:15:00",
		...over,
	}
}
function detailOf(i: IntakeItem, over: Partial<IntakeDetail> = {}): IntakeDetail {
	return {
		...i,
		summary: "A signed delivery receipt.",
		fields: [{ key: "load_number", value: "L-00042", confidence: "High", source: "Load L-00042" }],
		read_error: null,
		read_truncated: false,
		body: "Attached is the POD.",
		files: [{ name: "r1", file: "f1", file_name: "pod.pdf", url: "/private/files/pod.pdf" }],
		done_by: null,
		done_at: null,
		can_work: true,
		reading: true,
		type_fields: TYPE_FIELDS,
		...over,
	}
}
const pageOf = (items: IntakeItem[]): IntakePage => ({
	items,
	next_cursor: null,
	open_count: items.length,
	can_work: true,
	reading: true,
})

describe("intake helpers", () => {
	it("names types and the record a type is filed on", () => {
		expect(typeLabel("POD")).toBe("Proof of Delivery")
		expect(typeLabel(null)).toBe("Not Sorted")
		expect(notThisLabel("Rate Confirmation")).toBe("Not This Load")
		expect(notThisLabel("Quote Request")).toBe("Not This Customer")
		expect(notThisLabel("Carrier Packet")).toBe("Not This Carrier")
		expect(confirmLabel("Quote Request")).toBe("Create Draft Quote")
		expect(targetLabel("Carrier Packet")).toBe("Carrier")
		expect(changeLabel("POD")).toBe("Change Load")
		expect(confirmLabel("POD")).toBe("Confirm")
	})

	it("shows the type's fields in order, then anything else read", () => {
		const d = detailOf(item(), {
			fields: [
				{ key: "pieces", value: "22", confidence: "Medium" },
				{ key: "load_number", value: "L-00042", confidence: "High" },
			],
		})
		expect(fieldRows(d).map((f) => [f.key, f.value])).toEqual([
			["load_number", "L-00042"],
			["seal", ""],
			["pieces", "22"],
		])
		expect(fieldRows(d)[0].label).toBe("Load Number")
	})

	it("sends only the values a person changed; an emptied one removes it", () => {
		const d = detailOf(item())
		const draft = draftFrom(d)
		expect(changedFields(d, draft)).toEqual([])
		draft.seal = " 448120 "
		draft.load_number = ""
		expect(changedFields(d, draft)).toEqual([
			{ key: "load_number", value: "" },
			{ key: "seal", value: "448120" },
		])
	})

	it("says why Confirm waits", () => {
		const d = detailOf(item())
		expect(confirmBlocker(d)).toBeNull()
		expect(confirmBlocker({ ...d, document_type: null })).toBe("Pick what this is first.")
		expect(confirmBlocker({ ...d, document_type: "Other" })).toMatch(/Not Needed/)
		expect(confirmBlocker({ ...d, match: null })).toBe("Pick the record it goes on first.")
		// A match the reader can't open has no name: it can't be confirmed from here either.
		expect(
			confirmBlocker({ ...d, match: { doctype: "Load Order", name: null, title: null, url: null } }),
		).toMatch(/Pick the record/)
		expect(confirmBlocker({ ...d, can_work: false })).toMatch(/not file it/)
	})

	it("sends a document type per file only for a carrier packet, keeping what was picked", () => {
		const d = detailOf(item({ document_type: "Carrier Packet" }), {
			files: [
				{ name: "r1", file: "f1", file_name: "w9.pdf", url: "/w9.pdf" },
				{ name: "r2", file: "f2", file_name: "coi.pdf", url: "/coi.pdf" },
			],
		})
		const rows = packetRows(d)
		rows[0].document_type = "W-9"
		const again = packetRows(d, rows)
		expect(again[0].document_type).toBe("W-9")
		expect(confirmValues(d, again)).toEqual({
			documents: [
				{ file: "r1", document_type: "W-9", expiry_date: null },
				{ file: "r2", document_type: null, expiry_date: null },
			],
		})
		expect(confirmValues(detailOf(item()), again)).toBeUndefined()
		// A quote request sends the places the person picked; nothing guessed from the text.
		const quote = detailOf(item({ document_type: "Quote Request" }))
		expect(confirmValues(quote, [], { origin: "loc1", destination: "" })).toEqual({
			origin: "loc1",
			destination: null,
		})
	})

	it("knows files, lists and refreshes", () => {
		expect(fileKind({ file_name: "POD.PDF", url: "" })).toBe("pdf")
		expect(fileKind({ file_name: "photo.jpeg", url: "" })).toBe("image")
		expect(fileKind({ file_name: "notes.docx", url: "" })).toBe("other")
		expect(fileSummary(detailOf(item()).files)).toBe("1 PDF")
		expect(fileSummary([])).toBe("No files")
		expect(searchArgs("open", " acme ", "20")).toEqual({
			view: "open",
			limit: 20,
			query: "acme",
			cursor: "20",
		})
		expect(keepSelection(pageOf([item(), item({ name: "i2" })]), "i2")).toBe("i2")
		expect(keepSelection(pageOf([item()]), "gone")).toBe("i1")
		expect(holdRefresh({ dialog: false, editing: false, picked: false })).toBe(false)
		expect(holdRefresh({ dialog: false, editing: true, picked: false })).toBe(true)
		expect(holdRefresh({ dialog: false, editing: false, picked: true })).toBe(true)
		expect(holdRefresh({ dialog: true, editing: false, picked: false })).toBe(true)
	})
})

describe("Intake page", () => {
	beforeEach(() => {
		setActivePinia(createPinia())
		vi.mocked(get).mockReset()
	})

	async function mountPage() {
		const { default: Page } = await import("@/pages/Intake.vue")
		const router = createRouter({
			history: createMemoryHistory(),
			routes: [{ path: "/:p(.*)*", component: Page }],
		})
		return mount(Page, {
			global: {
				plugins: [router],
				stubs: {
					WritePreviewDialog: true,
					ToneBadge: true,
					VIcon: true,
					VectoSparkle: true,
					LinkValue: true,
				},
			},
		})
	}
	const serve = (items: IntakeItem[], details: Record<string, IntakeDetail>) =>
		vi.mocked(get).mockImplementation(async (method: string, args?: Record<string, unknown>) => {
			if (method === "vecto.api.intake.get") return details[args?.name as string]
			return pageOf(items)
		})

	it("lists items and shows the first one's match and fields", async () => {
		const one = item()
		serve(
			[
				one,
				item({ name: "i2", subject: "Need a truck", state: "Needs Review", document_type: "Quote Request" }),
			],
			{
				i1: detailOf(one),
			},
		)
		const w = await mountPage()
		await flushPromises()
		expect(w.findAll('[role="option"]')).toHaveLength(2)
		expect(w.find('[data-part="vecto.intake.match"]').text()).toContain("load number L-00042 in the subject")
		expect(w.find('[data-part="vecto.intake.fields"]').text()).toContain("L-00042")
		expect(w.find('[data-part="vecto.intake.viewer"] iframe').attributes("src")).toBe(
			"/private/files/pod.pdf#view=FitH",
		)
		const confirm = w
			.findAll('[data-part="vecto.intake.actions"] button')
			.find((b) => b.text() === "Confirm")!
		expect(confirm.attributes("disabled")).toBeUndefined()
	})

	it("with reading off, says so and lets the person fill the fields in", async () => {
		const one = item({ state: "New", document_type: null, match: null, match_reason: null })
		serve([one], { i1: detailOf(one, { reading: false, fields: [], summary: null }) })
		const w = await mountPage()
		await flushPromises()
		expect(w.find('[data-part="vecto.intake.reading_off"]').exists()).toBe(true)
		const confirm = w
			.findAll('[data-part="vecto.intake.actions"] button')
			.find((b) => b.text() === "Confirm")!
		expect(confirm.attributes("disabled")).toBeDefined()
		expect(w.text()).toContain("Pick what this is first.")
	})

	it("a done item shows where it was filed and no actions", async () => {
		const one = item({
			state: "Done",
			result: { doctype: "Load Order", name: "lo1", title: "L-00042", url: "/vecto/loads/L-00042" },
		})
		serve([one], { i1: detailOf(one, { done_by: "Dana", done_at: "2026-12-30 10:20:00" }) })
		const w = await mountPage()
		await flushPromises()
		expect(w.find('[data-part="vecto.intake.match"]').text()).toContain("Filed on L-00042")
		expect(w.find('[data-part="vecto.intake.actions"]').exists()).toBe(false)
	})

	it("drops an older answer for an item that is no longer picked", async () => {
		const a = item()
		const b = item({ name: "i2", subject: "Second" })
		const slow: { resolve?: (v: IntakeDetail) => void } = {}
		vi.mocked(get).mockImplementation(async (method: string, args?: Record<string, unknown>) => {
			if (method === "vecto.api.intake.get")
				return args?.name === "i1" ? new Promise<IntakeDetail>((r) => (slow.resolve = r)) : detailOf(b)
			return pageOf([a, b])
		})
		const w = await mountPage()
		await flushPromises()
		await w.findAll('[role="option"]')[1].trigger("click")
		await flushPromises()
		slow.resolve!(detailOf(a))
		await flushPromises()
		expect(w.find('[data-part="vecto.document"]').exists()).toBe(false)
		expect(w.find("h2.truncate").text()).toBe("Second")
	})

	it("opens another matched item after one, and names the record matched", async () => {
		const a = item({ match_reason: "Picked by Dana." })
		const b = item({
			name: "i2",
			subject: "Second",
			match: { doctype: "Load Order", name: "lo2", title: "L-00052", url: null },
		})
		serve([a, b], { i1: detailOf(a), i2: detailOf(b) })
		const w = await mountPage()
		await flushPromises()
		expect(w.find('[data-part="vecto.intake.match_record"]').text()).toContain("L-00042")
		await w.findAll('[role="option"]')[1].trigger("click")
		await flushPromises()
		expect(w.find("h2.truncate").text()).toBe("Second")
		expect(w.find('[data-part="vecto.intake.match_record"]').text()).toContain("L-00052")
	})

	it("Confirm waits for Match after another record is picked", async () => {
		const one = item()
		serve([one], { i1: detailOf(one) })
		const w = await mountPage()
		await flushPromises()
		await w
			.findAll('[data-part="vecto.intake.match"] button')
			.find((b) => b.text() === "Change Load")!
			.trigger("click")
		w.findComponent({ name: "LinkValue" }).vm.$emit("update:modelValue", "lo9", "L-00099")
		await flushPromises()
		const confirm = w
			.findAll('[data-part="vecto.intake.actions"] button')
			.find((b) => b.text() === "Confirm")!
		expect(confirm.attributes("disabled")).toBeDefined()
		expect(w.text()).toContain("Click Match to use the record you picked first.")
		expect(live.busy?.()).toBe(true)
	})

	it("while editing, the record can't be changed; Refresh puts back a record picked but not matched", async () => {
		const one = item()
		serve([one], { i1: detailOf(one) })
		const w = await mountPage()
		await flushPromises()
		await w
			.findAll('[data-part="vecto.intake.match"] button')
			.find((b) => b.text() === "Change Load")!
			.trigger("click")
		w.findComponent({ name: "LinkValue" }).vm.$emit("update:modelValue", "lo9", "L-00099")
		await flushPromises()
		expect(live.busy?.()).toBe(true)
		await w.find('button[aria-label="Refresh"]').trigger("click")
		await flushPromises()
		expect(live.busy?.()).toBe(false)
		await w
			.findAll('[data-part="vecto.intake.actions"] button')
			.find((b) => b.text() === "Edit")!
			.trigger("click")
		expect(w.findAll('[data-part="vecto.intake.match"] button').some((b) => b.text() === "Change Load")).toBe(
			false,
		)
	})

	it("after a write, the actions wait until the item reads again", async () => {
		const one = item()
		const slow: { resolve?: (v: IntakeDetail) => void } = {}
		let reads = 0
		vi.mocked(get).mockImplementation(async (method: string) => {
			if (method === "vecto.api.intake.get")
				return ++reads === 1 ? detailOf(one) : new Promise<IntakeDetail>((r) => (slow.resolve = r))
			return pageOf([one])
		})
		const w = await mountPage()
		await flushPromises()
		await w
			.findAll('[data-part="vecto.intake.actions"] button')
			.find((b) => b.text() === "Not This Load")!
			.trigger("click")
		await flushPromises()
		w.findComponent({ name: "WritePreviewDialog" }).vm.$emit("done", { ok: true })
		await flushPromises()
		expect(w.find('[data-part="vecto.intake.actions"]').exists()).toBe(false)
		slow.resolve!(detailOf(one, { modified: "2026-12-30 10:16:00" }))
		await flushPromises()
		expect(w.find('[data-part="vecto.intake.actions"]').exists()).toBe(true)
	})

	it("a live refresh waits while an edit is open, even before a change", async () => {
		const one = item()
		serve([one], { i1: detailOf(one) })
		const w = await mountPage()
		await flushPromises()
		expect(live.busy?.()).toBe(false)
		await w
			.findAll('[data-part="vecto.intake.actions"] button')
			.find((b) => b.text() === "Edit")!
			.trigger("click")
		expect(live.busy?.()).toBe(true)
	})
})
