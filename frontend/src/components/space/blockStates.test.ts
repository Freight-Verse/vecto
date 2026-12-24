import { describe, expect, it } from "vitest"
import type { SpaceBlock } from "@/types"
import { blockState, detailRows, detailText, reportDetails, shownTime, type BlockFacts } from "./blockStates"

const block = (extra: Partial<SpaceBlock> = {}): SpaceBlock => ({
	instance: "b1",
	component: "vecto.load.list",
	version: "^1.0",
	layout: { x: 0, y: 0, w: 12 },
	config: {},
	bindings: {},
	takes: [],
	state: "ok",
	message: null,
	title: "Loads",
	app: "vecto",
	component_version: "1.0.0",
	...extra,
})
const facts = (extra: Partial<BlockFacts> = {}): BlockFacts => ({
	block: block(),
	loaded: true,
	importFailed: false,
	failed: null,
	attempts: 0,
	denied: false,
	hasRecord: false,
	bar: false,
	roles: ["Dispatcher"],
	allRoles: ["Dispatcher"],
	...extra,
})

describe("blockState", () => {
	it("renders the block when nothing is wrong", () => {
		expect(blockState(facts())).toBeNull()
	})

	it("calls a failed code file an update, calm and with one Reload (213), or defers to the bar (213b)", () => {
		const v = blockState(
			facts({ importFailed: true, failed: "Failed to fetch dynamically imported module" }),
		)!
		expect(v).toMatchObject({
			state: "updated",
			tone: "info",
			alert: false,
			actions: ["reload"],
			updated: true,
		})
		expect(v.title).toBe("Vecto was updated")
		const bar = blockState(facts({ loaded: false, bar: true }))!
		expect(bar).toMatchObject({ state: "after_reload", actions: [], updated: true })
		expect(bar.title).toBe("Loads shows after reload")
	})

	it("names the block that couldn't load; Report Problem becomes the main action after two tries (214, 216)", () => {
		const first = blockState(facts({ failed: "TypeError", attempts: 1 }))!
		expect(first).toMatchObject({ state: "error", tone: "danger", alert: true })
		expect(first.title).toBe("Loads couldn't load")
		expect(first.actions).toEqual(["copy", "report", "retry"])
		expect(first.text).not.toContain("TypeError")
		const again = blockState(facts({ failed: "TypeError", attempts: 2 }))!
		expect(again.state).toBe("repeated")
		expect(again.actions).toEqual(["copy", "retry", "report"])
	})

	it("says what isn't installed and who can't see a block, with nothing to try again (217, 217a)", () => {
		const missing = blockState(
			facts({ block: block({ state: "unavailable", title: "Live Map", app: "roadwatch" }) }),
		)!
		expect(missing).toMatchObject({ state: "not_installed", tone: "neutral", actions: [] })
		expect(missing.text).toContain("roadwatch")
		const noAccess = blockState(facts({ block: block({ state: "no_access", title: "Carrier Pay" }) }))!
		expect(noAccess.title).toBe("No access to Carrier Pay")
		expect(noAccess.text).toContain("Your role (Dispatcher)")
		expect(noAccess.text).toContain("Ask a TMS Admin")
		expect(blockState(facts({ denied: true, hasRecord: true }))!.text).toContain("this record")
		// An admin is never told to ask an admin.
		const tmsAdmin = facts({ denied: true, roles: ["TMS Admin"], allRoles: ["TMS Admin", "Dispatcher"] })
		expect(blockState(tmsAdmin)!.text).toBe(
			"Your role (TMS Admin) can't see this block. Ask a System Manager if you need it.",
		)
		const manager = facts({ denied: true, roles: ["System Manager"], allRoles: ["System Manager"] })
		expect(blockState(manager)!.text).toBe("Your role (System Manager) can't see this block.")
	})

	it("doesn't offer a reload for another app's block this page has no screens for", () => {
		const other = blockState(
			facts({ block: block({ component: "acme.lane.insights", app: "acme" }), loaded: false }),
		)!
		expect(other).toMatchObject({ state: "no_frontend", actions: [], updated: false })
		expect(other.text).toContain("acme")
		expect(blockState(facts({ loaded: false }))!.state).toBe("updated") // a core block: a newer build
	})

	it("puts access and installation ahead of an update or a crash", () => {
		expect(blockState(facts({ block: block({ state: "no_access" }), importFailed: true }))!.state).toBe(
			"no_access",
		)
		expect(blockState(facts({ importFailed: true, failed: "x" }))!.state).toBe("updated")
	})
})

describe("report details", () => {
	it("sends technical details only, the time as an instant with its offset", () => {
		const d = reportDetails({
			block: block(),
			appVersion: "0.2.0-dev",
			build: "Cc7VAeoB",
			page: "Loads",
			path: "/vecto/loads",
			error: "TypeError: x",
			attempts: 1,
			now: new Date("2026-12-24T08:42:08Z"),
		})
		expect(Object.keys(d).sort()).toEqual(
			[
				"app_version",
				"attempts",
				"build",
				"component",
				"component_version",
				"error",
				"page",
				"path",
				"time",
			].sort(),
		)
		expect(d.time).toBe("2026-12-24T08:42:08.000Z")
		const rows = detailRows(d)
		expect(rows.map(([k]) => k)).toEqual([
			"Component",
			"Component Version",
			"App",
			"Page",
			"Time",
			"Error",
			"Attempts",
		])
		expect(rows[2][1]).toBe("vecto 0.2.0-dev · build Cc7VAeoB")
		expect(shownTime(String(d.time), "Asia/Kolkata")).toBe("24 Dec 2026, 14:12:08 GMT+5:30")
		expect(shownTime(String(d.time), "America/Chicago")).toBe("24 Dec 2026, 02:42:08 GMT-6")
		expect(detailText(rows).split("\n")[3]).toBe("Page: Loads · /vecto/loads")
	})
})
