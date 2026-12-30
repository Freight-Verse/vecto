import { describe, expect, it } from "vitest"
import {
	dotTone,
	metaLine,
	plainText,
	recordLink,
	timeAgo,
	workspaceInitials,
	type NotificationLog,
} from "./notifications"

describe("plainText", () => {
	it("strips tags and decodes entities", () => {
		expect(plainText('<b>L-00057</b> missed &amp; <span class="x">two</span>\n check calls')).toBe(
			"L-00057 missed & two check calls",
		)
		expect(plainText(null)).toBe("")
	})
})

describe("timeAgo", () => {
	const now = new Date("2026-12-14T12:00:00")
	it("uses short relative times, then the date", () => {
		expect(timeAgo("2026-12-14 11:59:40", now)).toBe("Just now")
		// Older than a week: the date the moment falls on (here the site's zone isn't set, so it's the same text).
		expect(timeAgo("2026-12-01 10:00:00", now)).toBe("2026-12-01")
		expect(timeAgo("2026-12-14 11:55:00", now)).toBe("5 min ago")
		expect(timeAgo("2026-12-14 09:59:00.123", now)).toBe("2 h ago")
		expect(timeAgo("2026-12-13 09:00:00", now)).toBe("Yesterday")
		expect(timeAgo("2026-12-10 12:00:00", now)).toBe("4 days ago")
		expect(timeAgo("2026-11-01 12:00:00", now)).toBe("2026-11-01")
		expect(timeAgo("not a date", now)).toBe("")
	})
})

describe("recordLink", () => {
	it("opens Load Orders in the SPA and the rest in Desk", () => {
		expect(recordLink({ document_type: "Load Order", document_name: "0193-ab" })).toEqual({
			spa: "/loads/0193-ab",
		})
		expect(recordLink({ document_type: "Sales Invoice", document_name: "SINV 1" })).toEqual({
			desk: "/app/sales-invoice/SINV%201",
		})
		expect(recordLink({ document_type: null, document_name: null })).toBeNull()
	})
})

describe("workspaceInitials", () => {
	it("takes two initials", () => {
		expect(workspaceInitials("FreightVerse Demo")).toBe("FD")
		expect(workspaceInitials("acme")).toBe("AC")
		expect(workspaceInitials("")).toBe("?")
	})
})

describe("compliance alerts (board 166)", () => {
	const now = new Date("2026-12-20T12:00:00")
	const log = (extra: Partial<NotificationLog>): NotificationLog => ({
		name: "n1",
		subject: "Swift Haul is Blocked",
		type: "Alert",
		read: 0,
		creation: "2026-12-20 11:55:00",
		document_type: "Carrier",
		document_name: "c1",
		source_doctype: "Compliance Event",
		source_name: "e1",
		from_user: null,
		...extra,
	})
	it("says who checked: the daily run or a person", () => {
		expect(metaLine(log({}), {}, now)).toBe("5 min ago · Daily Check")
		expect(
			metaLine(
				log({ from_user: "dana@example.com" }),
				{ "dana@example.com": { fullname: "Dana Ortiz" } },
				now,
			),
		).toBe("5 min ago · Check by Dana Ortiz")
		expect(metaLine(log({ source_doctype: null }), {}, now)).toBe("5 min ago")
	})
	it("colours the dot by the event's new state, once it is known", () => {
		expect(dotTone(log({}), { e1: "blocked" })).toBe("danger")
		expect(dotTone(log({}), { e1: "compliant" })).toBe("success")
		expect(dotTone(log({}), {})).toBeNull()
		expect(dotTone(log({ source_doctype: null }), { e1: "blocked" })).toBeNull()
	})
	it("opens carriers and compliance settings in the SPA", () => {
		expect(recordLink({ document_type: "Carrier", document_name: "c1" })).toEqual({ spa: "/carriers/c1" })
		expect(recordLink({ document_type: "Compliance Region", document_name: "US" })).toEqual({
			spa: "/settings/compliance",
		})
	})
})
