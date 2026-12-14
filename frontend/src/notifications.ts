import { get, post } from "@/api"
import { __ } from "@/translate"

// Notifications come from Frappe's own Notification Log (brief 0011); Vecto adds no DocType.
export type NotificationLog = {
	name: string
	subject: string | null
	type: string | null
	read: 0 | 1
	creation: string
	document_type: string | null
	document_name: string | null
}

const LOG = "frappe.desk.doctype.notification_log.notification_log"

export const notificationApi = {
	unreadCount: (user: string) =>
		get<number>("frappe.client.get_count", {
			doctype: "Notification Log",
			filters: { for_user: user, read: 0 },
		}),
	list: () =>
		get<{ notification_logs: NotificationLog[] }>(`${LOG}.get_notification_logs`, { limit: 20 }).then(
			(r) => r.notification_logs,
		),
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
	const when = new Date(creation.replace(" ", "T"))
	const minutes = Math.floor((now.getTime() - when.getTime()) / 60000)
	if (Number.isNaN(minutes)) return ""
	if (minutes < 1) return __("Just now")
	if (minutes < 60) return __("{0} min ago", [minutes])
	if (minutes < 24 * 60) return __("{0} h ago", [Math.floor(minutes / 60)])
	const days = Math.floor(minutes / (24 * 60))
	if (days === 1) return __("Yesterday")
	if (days < 7) return __("{0} days ago", [days])
	return creation.slice(0, 10)
}

/** Where a notification leads: Load Orders open in the SPA, everything else in Desk. */
export type RecordLink = { spa: string } | { desk: string }

export function recordLink(log: Pick<NotificationLog, "document_type" | "document_name">): RecordLink | null {
	if (!log.document_type || !log.document_name) return null
	if (log.document_type === "Load Order") return { spa: `/loads/${encodeURIComponent(log.document_name)}` }
	const slug = log.document_type.toLowerCase().replace(/ /g, "-")
	return { desk: `/app/${slug}/${encodeURIComponent(log.document_name)}` }
}

/** Initials for the workspace square: "FreightVerse Demo" → "FD". */
export function workspaceInitials(name: string): string {
	const words = name.trim().split(/\s+/).filter(Boolean)
	const letters = words.length > 1 ? words[0][0] + words[1][0] : (words[0] ?? "?").slice(0, 2)
	return letters.toUpperCase()
}
