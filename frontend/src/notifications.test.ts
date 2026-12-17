import { describe, expect, it } from "vitest"
import { plainText, recordLink, timeAgo, workspaceInitials } from "./notifications"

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
