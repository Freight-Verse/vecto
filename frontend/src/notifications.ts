import { parseServerTime } from "@/siteTime"
import { get, post } from "@/api"
import { COMPLIANCE } from "@/modules/carriers"
import type { Tone } from "@/list/tones"
import { __ } from "@/translate"
import type { ComplianceState } from "@/types"

// Notifications come from Frappe's own Notification Log (brief 0011); Vecto adds no DocType.
export type NotificationLog = {
	name: string
	subject: string | null
	type: string | null
	read: 0 | 1
	creation: string
	document_type: string | null
	document_name: string | null
	email_content?: string | null // the body (board 166); most logs have none
	from_user?: string | null
	source_doctype?: string | null // a compliance alert: its Compliance Event
	source_name?: string | null
}
export type UserInfo = Record<string, { fullname?: string }>

const LOG = "frappe.desk.doctype.notification_log.notification_log"

export const notificationApi = {
	unreadCount: (user: string) =>
		get<number>("frappe.client.get_count", {
			doctype: "Notification Log",
			filters: { for_user: user, read: 0 },
		}),
	list: () =>
		get<{ notification_logs: NotificationLog[]; user_info?: UserInfo }>(`${LOG}.get_notification_logs`, {
			limit: 20,
		}),
	// The new state of the compliance alerts' events, for the dot's colour; one request for the whole list.
	eventStates: (names: string[]) =>
		get<{ name: string; state_after: ComplianceState }[]>("frappe.client.get_list", {
			doctype: "Compliance Event",
			filters: { name: ["in", names] },
			fields: ["name", "state_after"],
			limit_page_length: names.length,
		}),
	markRead: (name: string) => post(`${LOG}.mark_as_read`, { docname: name }),
	markAllRead: () => post(`${LOG}.mark_all_as_read`),
}

const ENTITIES: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', "#39": "'", nbsp: " " }

/** Notification subjects are HTML; the panel shows plain text. */
export function plainText(html: string | null): string {
	return (html ?? "")
		.replace(/<[^>]*>/g, "")
		.replace(/&(amp|lt|gt|quot|#39|nbsp);/g, (_, e: string) => ENTITIES[e])
		.replace(/\s+/g, " ")
		.trim()
}

/** "Just now", "5 min ago", "2 h ago", "Yesterday", "3 days ago", then the date. Frappe times are site-local. */
export function timeAgo(creation: string, now: Date = new Date()): string {
	const when = parseServerTime(creation) ?? new Date(NaN)
	const minutes = Math.floor((now.getTime() - when.getTime()) / 60000)
	if (Number.isNaN(minutes)) return ""
	if (minutes < 1) return __("Just now")
	if (minutes < 60) return __("{0} min ago", [minutes])
	if (minutes < 24 * 60) return __("{0} h ago", [Math.floor(minutes / 60)])
	const days = Math.floor(minutes / (24 * 60))
	if (days === 1) return __("Yesterday")
	if (days < 7) return __("{0} days ago", [days])
	// The browser's own date of that moment, like every other converted time ("2026-12-29").
	const pad = (n: number) => String(n).padStart(2, "0")
	return `${when.getFullYear()}-${pad(when.getMonth() + 1)}-${pad(when.getDate())}`
}

/** The dot (board 166): a compliance alert takes its new state's colour; the rest show unread or read. */
export function dotTone(log: NotificationLog, states: Record<string, ComplianceState>): Tone | null {
	const state = log.source_doctype === "Compliance Event" && log.source_name ? states[log.source_name] : null
	return state ? COMPLIANCE[state].tone : null
}

/** The line under a compliance alert: "00:30 · Daily Check", "Yesterday · Check by Dana Ortiz" (board 166). */
export function metaLine(log: NotificationLog, users: UserInfo = {}, now: Date = new Date()): string {
	const when = timeAgo(log.creation, now)
	if (log.source_doctype !== "Compliance Event") return when
	const who = log.from_user
		? __("Check by {0}", [users[log.from_user]?.fullname || log.from_user])
		: __("Daily Check")
	return `${when} · ${who}`
}

/** Where a notification leads: loads, carriers and compliance settings open in the SPA, everything else in Desk. */
export type RecordLink = { spa: string } | { desk: string }

export function recordLink(log: Pick<NotificationLog, "document_type" | "document_name">): RecordLink | null {
	if (!log.document_type || !log.document_name) return null
	if (log.document_type === "Load Order") return { spa: `/loads/${encodeURIComponent(log.document_name)}` }
	if (log.document_type === "Carrier") return { spa: `/carriers/${encodeURIComponent(log.document_name)}` }
	if (log.document_type === "Compliance Region") return { spa: "/settings/compliance" }
	const slug = log.document_type.toLowerCase().replace(/ /g, "-")
	return { desk: `/app/${slug}/${encodeURIComponent(log.document_name)}` }
}

/** Initials for the workspace square: "FreightVerse Demo" → "FD". */
export function workspaceInitials(name: string): string {
	const words = name.trim().split(/\s+/).filter(Boolean)
	const letters = words.length > 1 ? words[0][0] + words[1][0] : (words[0] ?? "?").slice(0, 2)
	return letters.toUpperCase()
}
