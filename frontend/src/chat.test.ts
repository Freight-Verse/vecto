import { describe, expect, it } from "vitest"
import type { ReportPart } from "@/modules/aiReports"
import {
	applyEvent,
	changesByRecord,
	blocks,
	distinctTitles,
	isChatEvent,
	pageContext,
	pickerGroups,
	problemView,
	recentDay,
	renderText,
	stepOutcome,
	threadRows,
	type ChatMessage,
} from "./chat"

const answer = (over: Partial<ChatMessage> = {}): ChatMessage => ({
	name: "a1",
	role: "assistant",
	status: "streaming",
	content: "",
	parts: [],
	error_code: null,
	model: "m1",
	time: "2026-12-30 10:00:00",
	tool_calls: 0,
	...over,
})
const question = (name: string, content: string): ChatMessage =>
	answer({ name, role: "user", content, status: "done", model: null })

describe("a streamed answer", () => {
	it("joins text pieces, puts parts at their index, and takes the saved answer when done", () => {
		const messages = [answer()]
		const ev = { conversation: "c1", message: "a1" }
		applyEvent(messages, { ...ev, type: "text", delta: "Looking " })
		applyEvent(messages, { ...ev, type: "text", delta: "it up." })
		applyEvent(messages, {
			...ev,
			type: "part",
			index: 1,
			part: { type: "step", tool: "vecto_load_get", ok: true, code: null },
		})
		applyEvent(messages, { ...ev, type: "text", delta: "In transit." })
		expect(messages[0].parts).toEqual([
			{ type: "text", text: "Looking it up." },
			{ type: "step", tool: "vecto_load_get", ok: true, code: null },
			{ type: "text", text: "In transit." },
		])
		expect(messages[0].content).toBe("Looking it up.In transit.")

		// A part sent again (saved first, then shown) replaces itself instead of doubling.
		applyEvent(messages, {
			...ev,
			type: "part",
			index: 1,
			part: { type: "step", tool: "vecto_load_get", ok: false, code: "NOT_PERMITTED" },
		})
		expect(messages[0].parts).toHaveLength(3)

		const saved = [{ type: "text" as const, text: "Saved." }]
		applyEvent(messages, { ...ev, type: "done", status: "stopped", error_code: null, parts: saved })
		expect(messages[0].status).toBe("stopped")
		expect(messages[0].parts).toEqual(saved)
	})

	it("ignores an event for an answer it doesn't show, and anything that isn't a chat event", () => {
		const messages = [answer()]
		expect(applyEvent(messages, { conversation: "c1", message: "other", type: "text", delta: "x" })).toBe(
			false,
		)
		expect(messages[0].parts).toEqual([])
		expect(isChatEvent({ conversation: "c1", message: "a1", type: "text" })).toBe(true)
		expect(isChatEvent({ conversation: "c1", type: "text" })).toBe(false)
		expect(isChatEvent(null)).toBe(false)
	})
})

describe("how an answer reads", () => {
	it("groups steps that follow each other and keeps each card's index", () => {
		const out = blocks([
			{ type: "step", tool: "a", ok: true, code: null },
			{ type: "step", tool: "b", ok: true, code: null },
			{ type: "text", text: "  " },
			{ type: "text", text: "Two loads." },
			{
				type: "preview",
				tool: "t",
				method: "m",
				label: "Tender Load",
				args: {},
				preview: { changes: [] },
				outcome: null,
			},
			{ type: "problem", code: "PROVIDER_BUSY", message: "Busy." },
		])
		expect(out.map((b) => b.kind)).toEqual(["steps", "text", "preview", "problem"])
		expect(out[0].kind === "steps" && out[0].steps.map((s) => s.tool)).toEqual(["a", "b"])
		expect(out[2].kind === "preview" && out[2].index).toBe(4)
	})

	it("shows a table or chart answer as a report card after its step", () => {
		const report = {
			type: "report",
			spec: { doctype: "Load Order", filters: [], measure: "count", show_as: "bar" },
			rows: [],
			left_out: 0,
			total: 0,
			show_as: "bar",
			description: { data: "Loads", period: "All time", grouped_by: "—", measure: "Count of loads" },
			columns: [],
			currencies: [],
			units: [],
			range: null,
		} satisfies ReportPart
		const out = blocks([{ type: "step", tool: "vecto_ai_reports_run", ok: true, code: null }, report])
		expect(out.map((b) => b.kind)).toEqual(["steps", "report"])
		expect(out[1].kind === "report" && out[1].index).toBe(1)
	})

	it("notes a change of model once, before the question that used it, and gives each answer its question", () => {
		const rows = threadRows(
			[
				question("q1", "First?"),
				answer({ name: "a1", model: "m1", status: "done" }),
				question("q2", "Second?"),
				answer({ name: "a2", model: "m1", status: "done" }),
				question("q3", "Third?"),
				answer({ name: "a3", model: "m2", status: "done" }),
			],
			(m) => `Model ${m}`,
		)
		expect(rows.filter((r) => r.kind === "switched")).toEqual([
			{ kind: "switched", model: "Model m2", key: "switch-q3" },
		])
		expect(rows.findIndex((r) => r.kind === "switched")).toBe(4)
		const last = rows[rows.length - 1]
		expect(last.kind === "message" && last.question).toBe("Third?")
	})

	it("says what a step did and what a problem needs", () => {
		expect(stepOutcome({ type: "step", tool: "x", ok: true, code: null })).toBe("done")
		expect(stepOutcome({ type: "step", tool: "x", ok: false, code: "NOT_PERMITTED" })).toBe(
			"not allowed for your role",
		)
		expect(stepOutcome({ type: "step", tool: "x", ok: false, code: "RECORD_CHANGED" })).toBe("record changed")
		expect(problemView("KEY_FAILED", true)).toMatchObject({ tone: "warning", action: "settings" })
		expect(problemView("KEY_FAILED", false).action).toBeNull()
		expect(problemView("DAILY_LIMIT", true)).toMatchObject({ tone: "warning", action: null }) // no Try Again
		expect(problemView("PROVIDER_BUSY", false)).toMatchObject({ tone: "danger", action: "retry" })
		expect(problemView("SOMETHING_NEW", false).action).toBe("retry")
	})
})

describe("model text", () => {
	it("never becomes markup the model chose", () => {
		const html = renderText('<img src=x onerror="alert(1)"> **bold** `<b>`\n[link](javascript:alert(1))')
		expect(html).not.toContain("<img")
		expect(html).not.toContain("<b>")
		expect(html).not.toContain("<a")
		expect(html).toContain("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;")
		expect(html).toContain("<strong>bold</strong>")
		expect(html).toContain("<code>&lt;b&gt;</code>")
	})

	it("keeps paragraphs, lines and lists", () => {
		expect(renderText("Two loads:\n- L-00042\n- L-00047\n\nBoth late.")).toBe(
			"<p>Two loads:</p><ul><li>L-00042</li><li>L-00047</li></ul><p>Both late.</p>",
		)
		expect(renderText("1. First\n2. Second")).toBe("<ol><li>First</li><li>Second</li></ol>")
		expect(renderText("one\ntwo")).toBe("<p>one<br>two</p>")
	})
})

describe("the page Vecto AI is told about", () => {
	it("names a record page's record, and only the page elsewhere", () => {
		expect(pageContext("load", { loadRef: "L-00042" }, "L-00042")).toEqual({
			route: "load",
			label: "L-00042",
			doctype: "Load Order",
			record: "L-00042",
		})
		expect(pageContext("loads", {}, "Loads")).toEqual({ route: "loads", label: "Loads" })
		expect(pageContext(null, {}, null)).toEqual({ route: null, label: null })
	})
})

describe("Recent days", () => {
	it("uses the site's calendar, not the browser's", () => {
		// 03:00 UTC on the 31st is still the 30th in Chicago.
		const now = new Date("2026-12-31T03:00:00Z")
		expect(recentDay("2026-12-30 21:00:00", now, "America/Chicago")).toBe("Today")
		expect(recentDay("2026-12-29 08:00:00", now, "America/Chicago")).toBe("Yesterday")
		expect(recentDay("2026-12-01 08:00:00", now, "America/Chicago")).toBe("2026-12-01")
		expect(recentDay(null, now, "America/Chicago")).toBe("")
	})
})

describe("a card's records", () => {
	it("groups changes by the record they change, named by number and never by ID", () => {
		const groups = changesByRecord([
			{
				doctype: "Load Order",
				name: "u1",
				field: "status",
				from: "Open",
				to: "Tendered",
				record_title: "L-00042",
			},
			{
				doctype: "Load Order",
				name: "u1",
				field: "carrier_cost",
				from: null,
				to: 1850,
				record_title: "L-00042",
			},
			{ doctype: "Tender", name: "u2", field: "status", from: null, to: "Sent", record_title: "" },
		])
		expect(groups.map((g) => [g.record, g.changes.length])).toEqual([
			["Load Order L-00042", 2],
			["Tender", 1],
		])
	})
})

describe("the saved answer", () => {
	it("a done event's parts rebuild the answer's text, deltas missed on the way included", () => {
		const m = {
			name: "a1",
			role: "assistant" as const,
			status: "streaming" as const,
			content: "Two",
			parts: [{ type: "text" as const, text: "Two" }],
			error_code: null,
			model: "m1",
			time: "",
			tool_calls: 0,
		}
		applyEvent([m], {
			conversation: "c1",
			message: "a1",
			type: "done",
			status: "done",
			parts: [
				{ type: "text", text: "Two loads. " },
				{ type: "step", tool: "t", ok: true, code: null },
				{ type: "text", text: "Both late." },
			],
		} as never)
		expect(m.content).toBe("Two loads. Both late.")
	})
})

describe("models with one title", () => {
	it("show their Model ID only when a title is shared", () => {
		const items = [
			{ title: "GPT X", id: "gpt-x-01" },
			{ title: "GPT X", id: "gpt-x-06" },
			{ title: "Claude", id: "claude-1" },
		]
		const shown = distinctTitles(
			items,
			(m) => m.title,
			(m) => m.id,
		)
		expect(items.map(shown)).toEqual(["GPT X (gpt-x-01)", "GPT X (gpt-x-06)", "Claude"])
	})

	it("in the picker, two of my models with one title are told apart", () => {
		const own = (id: string) => ({ name: `own:openai:${id}`, title: "GPT X", own: true, provider: "OpenAI" })
		const groups = pickerGroups(
			{ ready: true, choose: true, models: [{ name: "m1", title: "Company" }, own("a"), own("b")] } as never,
			null,
		)
		expect(groups[1].rows.map((r) => r.label)).toEqual(["GPT X (a)", "GPT X (b)"])
	})

	it("in the picker, a model that reads files says so beside its own tag (Codex)", () => {
		const groups = pickerGroups(
			{
				ready: true,
				choose: true,
				models: [
					{ name: "m1", title: "Reader", provider: "Anthropic", tag: "Fast", reads_files: true },
					{ name: "m2", title: "Text", provider: "OpenAI" },
				],
			} as never,
			null,
		)
		const [reader, text] = groups[0].rows
		expect(reader.description).toBe("Anthropic · Reads Files")
		expect(reader.tag).toBe("Fast")
		expect(text.description).toBe("OpenAI")
	})
})
