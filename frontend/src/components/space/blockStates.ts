// Which state a block that can't show is in, and what it says (brief 0039, boards 213–218). Pure, so each cause is
// tested on its own; BlockHost supplies the facts and BlockState draws the result.
import type { IconName } from "@/icons"
import { __ } from "@/translate"
import type { SpaceBlock } from "@/types"
import type { BlockStateTone } from "./BlockState.vue"

export type BlockFacts = {
	block: SpaceBlock
	/** The component's code is in this build (the core registry has it). */
	loaded: boolean
	/** Loading its code file failed: a deploy replaced the files this page knows. */
	importFailed: boolean
	/** It threw while rendering; the message. */
	failed: string | null
	/** Failures so far, counted by Try Again. */
	attempts: number
	/** The server refused the record or data it reads. */
	denied: boolean
	/** It is bound to a record (No Access then speaks of the record). */
	hasRecord: boolean
	/** One bar for the whole page already asks to reload (213b). */
	bar: boolean
	/** The role named in No Access (the profile role). */
	roles: string[]
	/** Every role the viewer has: decides who they are told to ask. */
	allRoles: string[]
}

export type Action = "reload" | "retry" | "report" | "copy"
export type StateView = {
	state: string
	tone: BlockStateTone
	icon: IconName
	title: string
	text: string
	alert: boolean
	actions: Action[] // the main one last
	updated: boolean // counts toward the one bar
}

// Who to ask: a TMS Admin, unless the viewer is one (then a System Manager, who can grant any role).
function noAccessText(f: BlockFacts): string {
	const what =
		f.denied && f.hasRecord
			? __("You can't see this record.")
			: f.roles.length
				? __("Your role ({0}) can't see this block.", [f.roles.join(", ")])
				: __("You can't see this block.")
	if (f.allRoles.includes("System Manager")) return what
	const ask = f.allRoles.includes("TMS Admin")
		? __("Ask a System Manager if you need it.")
		: __("Ask a TMS Admin if you need it.")
	return `${what} ${ask}`
}

const CORE_APP = "vecto"

export function blockName(b: SpaceBlock): string {
	return b.title || b.component
}

/** The state to show, or null when the block renders. */
export function blockState(f: BlockFacts): StateView | null {
	const b = f.block
	const name = blockName(b)
	if (b.state === "no_access" || f.denied) {
		return {
			state: "no_access",
			tone: "neutral",
			icon: "lock",
			title: __("No access to {0}", [name]),
			text: noAccessText(f),
			alert: false,
			actions: [],
			updated: false,
		}
	}
	if (b.state === "unavailable") {
		return {
			state: "not_installed",
			tone: "neutral",
			icon: "notInstalled",
			title: __("{0} isn't installed", [name]),
			text: __(
				"This block comes from the {0} app, which isn't installed on this site. A System Manager can install it, or remove the block from this page.",
				[b.app],
			),
			alert: false,
			actions: [],
			updated: false,
		}
	}
	if (b.state === "needs_update") {
		return {
			state: "needs_update",
			tone: "neutral",
			icon: "notInstalled",
			title: __("{0} needs an update", [name]),
			text: __(
				"{0} is installed at version {1}, which this page doesn't support. A System Manager can update it.",
				[b.app, b.component_version || "?"],
			),
			alert: false,
			actions: [],
			updated: false,
		}
	}
	if (b.state === "needs_context") {
		return {
			state: "needs_context",
			tone: "neutral",
			icon: "notInstalled",
			title: __("{0} needs a connection", [name]),
			text: b.message || __("This block isn't connected to a record."),
			alert: false,
			actions: [],
			updated: false,
		}
	}
	// Another app's component with no screens in this page: extension bundles aren't loaded yet (ADR-0010), so a
	// reload wouldn't help. Say so plainly instead of offering one.
	if (!f.loaded && b.app !== CORE_APP) {
		return {
			state: "no_frontend",
			tone: "neutral",
			icon: "notInstalled",
			title: __("{0} isn't available here", [name]),
			text: __("This block comes from the {0} app, whose screens this page can't show yet.", [b.app]),
			alert: false,
			actions: [],
			updated: false,
		}
	}
	// The server knows a core component this page's code doesn't, or its file is gone: a newer build is deployed.
	if (f.importFailed || !f.loaded) {
		if (f.bar)
			return {
				state: "after_reload",
				tone: "neutral",
				icon: "refresh",
				title: __("{0} shows after reload", [name]),
				text: __("A new version of Vecto is ready. Use Reload in the bar above."),
				alert: false,
				actions: [],
				updated: true,
			}
		return {
			state: "updated",
			tone: "info",
			icon: "updated",
			title: __("Vecto was updated"),
			text: __("Reload to get the new version. Nothing you saved is lost."),
			alert: false,
			actions: ["reload"],
			updated: true,
		}
	}
	if (f.failed) {
		const repeated = f.attempts >= 2
		return {
			state: repeated ? "repeated" : "error",
			tone: "danger",
			icon: "failed",
			title: __("{0} couldn't load", [name]),
			text: repeated
				? __("Still not working. Report it so an admin can look.")
				: __("The rest of the page still works. Try again, or report it if it keeps happening."),
			alert: true,
			actions: repeated ? ["copy", "retry", "report"] : ["copy", "report", "retry"],
			updated: false,
		}
	}
	return null
}

export type ReportContext = {
	block: SpaceBlock
	appVersion: string
	build: string | null
	page: string
	path: string
	error: string | null
	attempts: number
	now?: Date
}

/** What Report Problem and Copy Details send: technical details only, never record data. */
export function reportDetails(c: ReportContext): Record<string, string | number> {
	const out: Record<string, string | number> = {
		component: c.block.component,
		component_version: c.block.component_version || c.block.version,
		app_version: c.appVersion,
		page: c.page,
		path: c.path,
		// An instant with its offset (UTC), so an admin in another zone reads the same moment.
		time: (c.now ?? new Date()).toISOString(),
		attempts: c.attempts,
	}
	if (c.build) out.build = c.build
	if (c.error) out.error = c.error
	return out
}

/** The rows Technical Details and the report dialog show (boards 214a, 215). */
export function detailRows(d: Record<string, string | number>): [string, string][] {
	const rows: [string, string][] = [
		[__("Component"), String(d.component)],
		[__("Component Version"), String(d.component_version ?? "")],
		[__("App"), d.build ? `vecto ${d.app_version} · build ${d.build}` : `vecto ${d.app_version}`],
		[__("Page"), `${d.page} · ${d.path}`],
		[__("Time"), shownTime(String(d.time))],
	]
	if (d.error) rows.push([__("Error"), String(d.error)])
	rows.push([__("Attempts"), String(d.attempts)])
	return rows
}

/** "23 Dec 2026, 14:12:08 GMT+5:30": the reader's own zone, named (board 214a). The report keeps the ISO instant. */
export function shownTime(iso: string, timeZone?: string): string {
	const at = new Date(iso)
	if (Number.isNaN(at.getTime())) return iso
	return new Intl.DateTimeFormat("en-GB", {
		day: "numeric",
		month: "short",
		year: "numeric",
		hour: "2-digit",
		minute: "2-digit",
		second: "2-digit",
		hour12: false,
		timeZone,
		timeZoneName: "short",
	}).format(at)
}

/** The text Copy Details puts on the clipboard: the same rows. */
export function detailText(rows: [string, string][]): string {
	return rows.map(([k, v]) => `${k}: ${v}`).join("\n")
}
