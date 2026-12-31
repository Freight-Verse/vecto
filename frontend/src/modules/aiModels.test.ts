import { describe, expect, it } from "vitest"
import { blocks, pickerGroups, type ChatStatus } from "@/chat"
import {
	chosenModels,
	looksLikeHttps,
	modelDraft,
	modelValues,
	providerBadge,
	shownKey,
	toggled,
	typedIds,
	whoCanUse,
	type AiModel,
} from "./aiModels"

const model = (over: Partial<AiModel> = {}): AiModel => ({
	name: "Claude Sonnet 5.5",
	title: "Claude Sonnet 5.5",
	flow_title: "Claude Sonnet 5.5",
	provider: "anthropic",
	provider_label: "Anthropic",
	kind: "anthropic",
	model_id: "claude-sonnet-5-5",
	tag: "Balanced",
	note: "",
	roles: [],
	default_for: [],
	enabled: true,
	reads_files: false,
	sort_order: 10,
	ready: true,
	version: "v1",
	...over,
})

describe("AI Models helpers", () => {
	it("shows a key only as set and its last four", () => {
		expect(shownKey({ key_set: false, key_last4: null })).toBe("Not Set")
		expect(shownKey({ key_set: true, key_last4: "a91c" })).toBe("••••••••a91c")
		expect(shownKey({ key_set: true, key_last4: null })).toBe("••••••••")
	})

	it("names each provider state and who can use a model", () => {
		expect(providerBadge("connected")).toEqual({ label: "Connected", tone: "success" })
		expect(providerBadge("no_key").tone).toBe("warning")
		expect(whoCanUse([])).toBe("TMS Admins Only")
		expect(whoCanUse(["Dispatcher", "Tracking Rep"])).toBe("Dispatcher, Tracking Rep")
	})

	it("saves only what changed on a model, and a display name equal to Flow's title is no change", () => {
		const m = model({ roles: ["Dispatcher"] })
		const d = modelDraft(m)
		expect(d.display_name).toBe("")
		expect(modelValues(m, d)).toEqual({})
		d.roles = toggled(toggled(d.roles, "Dispatcher"), "Dispatcher") // off and on again: the same set
		expect(modelValues(m, d)).toEqual({})
		d.enabled = false
		d.note = "  Everyday work "
		d.default_for = ["Dispatcher"]
		expect(modelValues(m, d)).toEqual({ enabled: 0, note: "Everyday work", default_for: ["Dispatcher"] })
	})

	it("connects the models turned on with the tags chosen", () => {
		const found = [
			{ model_id: "a", title: "A", tag: "Best", tools: true, known: false },
			{ model_id: "b", title: "B", tag: "Fast", tools: true, known: false },
		]
		expect(chosenModels(found, { a: true, b: false }, { a: "Balanced" })).toEqual([
			{ model_id: "a", title: "A", tag: "Balanced" },
		])
	})

	it("reads typed Model IDs and checks a Base URL is https", () => {
		expect(typedIds("m1, m2\nm1\n ")).toEqual(["m1", "m2"])
		expect(looksLikeHttps("https://llm.example.com/v1")).toBe(true)
		expect(looksLikeHttps("http://llm.example.com/v1")).toBe(false)
		expect(looksLikeHttps("https://u:p@llm.example.com")).toBe(false)
		expect(looksLikeHttps("https://llm.example.com/v1?key=1")).toBe(false)
		expect(looksLikeHttps("llm.example.com")).toBe(false)
	})
})

describe("the model picker (board 123)", () => {
	const status = (over: Partial<ChatStatus> = {}): ChatStatus => ({
		ready: true,
		reason: null,
		models: [
			{
				name: "s",
				title: "Claude Sonnet 5.5",
				provider: "anthropic",
				tag: "Balanced",
				note: "everyday work",
			},
			{ name: "h", title: "Claude Haiku 5.5", provider: "anthropic", tag: "Fast" },
		],
		unavailable: [
			{ name: "f", title: "Claude Fable 5.2", provider: "anthropic", tag: "Best", roles: ["TMS Admin"] },
		],
		default: "s",
		choose: true,
		can_manage: false,
		max_tool_calls: 10,
		max_tokens: 8000,
		tokens_today: 0,
		...over,
	})

	it("lists the company's models with the greyed ones last, saying who may use them", () => {
		const [company] = pickerGroups(status(), "h")
		expect(company.group).toBe("Company")
		expect(company.rows.map((r) => [r.name, r.selected, r.disabled])).toEqual([
			["s", false, false],
			["h", true, false],
			["f", false, true],
		])
		expect(company.rows[0].description).toBe("anthropic · everyday work")
		expect(company.rows[2].description).toBe("anthropic · TMS Admin only")
	})

	it("lists the person's own key's models under My Models", () => {
		const own = {
			name: "own:anthropic:claude-fable-5-2",
			title: "Claude Fable 5.2",
			provider: "Anthropic",
			own: true,
		}
		const groups = pickerGroups(status({ models: [...status().models, own] }), own.name)
		expect(groups.map((g) => g.group)).toEqual(["Company", "My Models"])
		expect(groups[0].rows.map((r) => r.name)).not.toContain(own.name)
		expect(groups[1].rows.map((r) => [r.name, r.selected])).toEqual([[own.name, true]])
	})

	it("is hidden when choosing is off, chat isn't ready, or there's nothing to choose", () => {
		expect(pickerGroups(status({ choose: false }), "s")).toEqual([])
		expect(pickerGroups(status({ ready: false }), "s")).toEqual([])
		expect(pickerGroups(status({ models: [status().models[0]], unavailable: [] }), "s")).toEqual([])
		expect(pickerGroups(null, null)).toEqual([])
	})

	it("shows the note that another model answered", () => {
		expect(
			blocks([
				{ type: "notice", text: "Opus didn't answer" },
				{ type: "text", text: "Hi" },
			]),
		).toEqual([
			{ kind: "notice", text: "Opus didn't answer", key: "0" },
			{ kind: "text", text: "Hi", key: "1" },
		])
	})
})
