// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { defineComponent, h } from "vue"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	return {
		Button: dc({
			props: { label: String, disabled: Boolean },
			emits: ["click"],
			setup:
				(p, { emit, slots }) =>
				() =>
					h("button", { disabled: p.disabled, onClick: () => emit("click") }, p.label ?? slots.default?.()),
		}),
		Select: dc({
			props: { modelValue: String, options: Array },
			emits: ["update:modelValue"],
			setup: () => () => h("select"),
		}),
		TabButtons: dc({
			name: "TabButtons",
			props: { modelValue: String, options: Array },
			emits: ["update:modelValue"],
			setup: () => () => h("div"),
		}),
		toast: { success: vi.fn(), error: vi.fn() },
	}
})

const get = vi.fn()
vi.mock("@/api", async (orig) => ({
	...(await orig<typeof import("@/api")>()),
	get: (...a: unknown[]) => get(...a),
}))
const push = vi.fn()
vi.mock("vue-router", () => ({ useRouter: () => ({ push }) }))
const open = vi.fn()
vi.mock("@/stores/chat", () => ({ useChat: () => ({ open }) }))

import SettingsAiUsage from "./SettingsAiUsage.vue"
import SettingsMyAiUsage from "./SettingsMyAiUsage.vue"
import { dayHeights, limitShare, tokens, usageCsv, type UsageSummary, modelRowKey } from "@/modules/aiUsage"

const Frame = defineComponent({
	setup:
		(_p, { slots }) =>
		() =>
			h("div", [slots.actions?.(), slots.default?.()]),
})
const stubs = {
	SettingsFrame: Frame,
	DayBars: { props: ["days"], template: "<div data-test='bars'>{{ days.length }}</div>" },
	ToneBadge: { props: ["label"], template: "<span>{{ label }}</span>" },
}

const EVERYONE: UsageSummary = {
	period: "last_30_days",
	start: "2026-12-02",
	keys: "all",
	everyone: true,
	tiles: {
		tokens: 1_900_000,
		answers: 412,
		people: 23,
		people_own_key: 3,
		personal_tokens: 190_000,
		people_total: 31,
	},
	per_day: [
		{ date: "2026-12-30", tokens: 0 },
		{ date: "2026-12-31", tokens: 41_000 },
	],
	by_model: [
		{ title: "Claude Sonnet 5.5", key_kind: "Company", tokens: 1_710_000, answers: 380, share: 90 },
		{ title: "Own keys", key_kind: "Personal", tokens: 190_000, answers: 32, share: 10 },
	],
	by_person: [
		{
			user: "a@example.com",
			full_name: "Ana Ruiz",
			role: "Dispatcher",
			company_tokens: 120_000,
			own_tokens: 0,
			most_used: "Claude Sonnet 5.5",
		},
		{ user: null, full_name: "=SUM(A1)", role: null, company_tokens: 5, own_tokens: 0, most_used: null },
	],
}

const MINE: UsageSummary = {
	...EVERYONE,
	period: "this_month",
	everyone: false,
	by_person: undefined,
	by_model: [
		{ title: "Claude Sonnet 5.5", key_kind: "Company", tokens: 82_000, answers: 40, share: 82 },
		{ title: "Claude Fable 5.2", key_kind: "Personal", tokens: 18_000, answers: 4, share: 18 },
	],
	me: {
		company_tokens_today: 150_000,
		daily_limit: 200_000,
		changes_confirmed: 12,
		company_answers: 39,
		own_answers: 4,
		previews: 44,
		largest_conversations: [
			{
				conversation: "c1",
				title: "Uncovered pickups",
				model: "Claude Sonnet 5.5",
				own: false,
				tokens: 9000,
			},
		],
	},
}

describe("AI usage helpers", () => {
	it("writes tokens as the boards do", () => {
		expect([tokens(820), tokens(41_000), tokens(1_900_000), tokens(null)]).toEqual([
			"820",
			"41k",
			"1.9M",
			"0",
		])
	})
	it("scales days to the busiest and keeps a day with tokens visible", () => {
		expect(dayHeights([{ tokens: 0 }, { tokens: 1 }, { tokens: 1000 }])).toEqual([0, 2, 100])
		expect(dayHeights([{ tokens: 0 }])).toEqual([0])
	})
	it("keys two removed own models apart", () => {
		const removed = { key_kind: "Personal", title: "A removed model" }
		expect(modelRowKey(removed, 0)).not.toBe(modelRowKey(removed, 1))
	})
	it("caps the limit bar at 100", () => {
		expect([limitShare(150, 200), limitShare(500, 200), limitShare(5, 0)]).toEqual([75, 100, 0])
	})
	it("exports both tables and defuses a formula in a name", () => {
		const csv = usageCsv(EVERYONE)
		expect(csv).toContain("Own keys,Personal,190000,32,10")
		expect(csv).toContain("'=SUM(A1)")
		expect(usageCsv(MINE)).not.toContain("Most Used")
	})
})

describe("Settings · AI Usage (board 134)", () => {
	beforeEach(() => {
		setActivePinia(createPinia())
		get.mockReset()
	})

	it("reads everyone's use and shows own keys as one row", async () => {
		get.mockResolvedValue(EVERYONE)
		const w = mount(SettingsAiUsage, { global: { stubs } })
		await flushPromises()
		expect(get).toHaveBeenCalledWith("vecto.api.ai_usage.summary", {
			period: "last_30_days",
			keys: "all",
			everyone: 1,
		})
		expect(w.text()).toContain("23 of 31")
		expect(w.text()).toContain("3 with their own key")
		expect(w.find('[data-part="vecto.settings.ai_usage.by_model"]').text()).toContain("Own keys")
		expect(w.find('[data-part="vecto.settings.ai_usage.by_person"]').text()).toContain("Ana Ruiz")
	})

	it("drops a reply for a filter no longer shown", async () => {
		let first: (v: UsageSummary) => void = () => {}
		get
			.mockImplementationOnce(() => new Promise((r) => (first = r)))
			.mockResolvedValueOnce({
				...EVERYONE,
				keys: "company",
				tiles: { ...EVERYONE.tiles, tokens: 7 },
			})
		const w = mount(SettingsAiUsage, { global: { stubs } })
		await w.findComponent({ name: "TabButtons" }).vm.$emit("update:modelValue", "company")
		await flushPromises()
		first(EVERYONE) // the older reply comes last
		await flushPromises()
		expect(w.find('[data-part="vecto.settings.ai_usage.tiles"]').text()).toContain("7")
		expect(w.find('[data-part="vecto.settings.ai_usage.tiles"]').text()).not.toContain("1.9M")
	})

	it("says so when nobody used Vecto AI", async () => {
		get.mockResolvedValue({ ...EVERYONE, tiles: { ...EVERYONE.tiles, answers: 0, tokens: 0 } })
		const w = mount(SettingsAiUsage, { global: { stubs } })
		await flushPromises()
		expect(w.text()).toContain("No AI Use Yet")
		expect(w.find('[data-part="vecto.settings.ai_usage.by_model"]').exists()).toBe(false)
	})
})

describe("Settings · My AI Usage (board 133)", () => {
	beforeEach(() => {
		get.mockReset()
		push.mockReset()
		open.mockReset()
	})

	it("shows today against the limit, both kinds of key and the largest chats", async () => {
		get.mockResolvedValue(MINE)
		const w = mount(SettingsMyAiUsage, { global: { stubs } })
		await flushPromises()
		expect(get).toHaveBeenCalledWith("vecto.api.ai_usage.summary", { period: "this_month", keys: "all" })
		const today = w.find('[data-part="vecto.settings.my_ai_usage.today"]')
		expect(today.text()).toContain("150k")
		expect(today.text()).toContain("of your 200k daily limit")
		expect(today.find('[role="progressbar"]').attributes("aria-valuenow")).toBe("75")
		const tiles = w.find('[data-part="vecto.settings.my_ai_usage.tiles"]').text()
		expect(tiles).toContain("82k")
		expect(tiles).toContain("18k")
		expect(tiles).toContain("39 answers") // the service's distinct count, not the sum of model rows (40)
		expect(tiles).toContain("from 44 previews")
		expect(tiles).toContain("This Month · Company Keys")
		await w.find('[data-part="vecto.settings.my_ai_usage.largest"] button').trigger("click")
		expect(open).toHaveBeenCalledWith("c1")
		expect(push).toHaveBeenCalledWith({ name: "ai" })
	})

	it("lists a deleted chat's tokens without a link", async () => {
		const me = MINE.me!
		get.mockResolvedValue({
			...MINE,
			me: {
				...me,
				largest_conversations: [
					{ conversation: null, title: "A deleted chat", model: "M", own: false, tokens: 5 },
				],
			},
		})
		const w = mount(SettingsMyAiUsage, { global: { stubs } })
		await flushPromises()
		const largest = w.find('[data-part="vecto.settings.my_ai_usage.largest"]')
		expect(largest.text()).toContain("A deleted chat")
		expect(largest.find("button").exists()).toBe(false)
	})

	it("filters by period and key, and names the period the numbers are for", async () => {
		get.mockResolvedValueOnce(MINE).mockResolvedValueOnce({
			...MINE,
			period: "last_7_days",
			keys: "personal",
			by_model: [MINE.by_model[1]!], // the service leaves company rows out
		})
		const w = mount(SettingsMyAiUsage, { global: { stubs } })
		await flushPromises()
		w.findComponent({ name: "TabButtons" }).vm.$emit("update:modelValue", "personal")
		await flushPromises()
		expect(get).toHaveBeenLastCalledWith("vecto.api.ai_usage.summary", {
			period: "this_month",
			keys: "personal",
		})
		const tiles = w.find('[data-part="vecto.settings.my_ai_usage.tiles"]').text()
		expect(tiles).toContain("Last 7 Days · Your Key")
		expect(tiles).not.toContain("Company Keys") // left out, not shown as 0
		expect(w.find('[data-part="vecto.settings.my_ai_usage.largest"]').text()).toContain(
			"Largest Conversations · Last 7 Days",
		)
	})

	it("drops a reply for a filter no longer shown", async () => {
		let first: (v: UsageSummary) => void = () => {}
		get
			.mockImplementationOnce(() => new Promise((r) => (first = r)))
			.mockResolvedValueOnce({ ...MINE, keys: "company", by_model: [MINE.by_model[0]!] })
		const w = mount(SettingsMyAiUsage, { global: { stubs } })
		w.findComponent({ name: "TabButtons" }).vm.$emit("update:modelValue", "company")
		await flushPromises()
		first(MINE) // the older reply comes last
		await flushPromises()
		expect(w.find('[data-part="vecto.settings.my_ai_usage.tiles"]').text()).not.toContain("18k")
	})
})
