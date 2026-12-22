// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from "vitest"
import { mount } from "@vue/test-utils"
import { nextTick } from "vue"

// Stand-ins for Frappe UI: a button and a tooltip that shows its text.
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
		Tooltip: dc({
			props: { text: String },
			setup:
				(p, { slots }) =>
				() =>
					h("span", { "data-tip": p.text }, slots.default?.()),
		}),
	}
})

import SelectionBar from "./list/SelectionBar.vue"
import RecordChangedNotice from "./record/RecordChangedNotice.vue"
import ConnectionStatus from "./shell/ConnectionStatus.vue"
import { status } from "@/realtime"
import { resetPoll, setPollInterval } from "@/realtime/poll"

afterEach(() => {
	status.value = "offline"
	resetPoll()
})

describe("held list updates (board 194)", () => {
	it("says how many records changed and refreshes on request", async () => {
		const w = mount(SelectionBar, { props: { count: 3, held: 4, noun: ["load", "loads"] } })
		expect(w.get('[role="status"]').text()).toContain("4 loads updated")
		expect(w.html()).toContain("Held while rows are selected. Nothing on screen moved.")
		await w.get('[role="status"] button').trigger("click")
		expect(w.emitted("refresh")).toHaveLength(1)

		await w.setProps({ held: 1 })
		expect(w.get('[role="status"]').text()).toContain("1 load updated")
		await w.setProps({ held: 0, pending: true }) // polling: held, count unknown
		expect(w.get('[role="status"]').text()).toContain("Refresh due")
		expect(w.html()).toContain("Live updates are down, so what changed isn't known.")
		await w.setProps({ pending: false })
		expect(w.find('[role="status"]').exists()).toBe(false)
	})
})

describe("the changed notice (board 192)", () => {
	it("names who, when and what, keeps the edits, and offers See Changes and Reload", async () => {
		const w = mount(RecordChangedNotice, {
			props: { by: "Dana Whitfield", time: "12:52", summary: "Status Covering → Covered", edits: 2 },
		})
		expect(w.text()).toContain("Changed by Dana Whitfield at 12:52: Status Covering → Covered.")
		expect(w.text()).toContain("Your 2 unsaved edits are kept until you choose.")
		const [see, reload] = w.findAll("button")
		await see.trigger("click")
		await reload.trigger("click")
		expect(w.emitted("see")).toHaveLength(1)
		expect(w.emitted("reload")).toHaveLength(1)
	})
})

describe("the connection status (board 195)", () => {
	it("shows only while offline, with the interval, and only a dot when collapsed", async () => {
		setPollInterval(60)
		status.value = "live"
		const w = mount(ConnectionStatus, { props: { collapsed: false } })
		expect(w.find('[role="status"]').exists()).toBe(false)

		status.value = "offline"
		await nextTick()
		const line = w.get('[role="status"]')
		expect(line.text()).toBe("Offline · updating every 60 s")
		expect(line.attributes("aria-label")).toBe("Offline, updating every 60 seconds")
		expect(w.html()).toContain("Live updates are down. Screens refresh every 60 s.")

		await w.setProps({ collapsed: true })
		expect(w.get('[role="status"]').text()).toBe("")
	})
})
