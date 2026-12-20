import { defineStore } from "pinia"
import { notificationApi, type NotificationLog, type UserInfo } from "@/notifications"
import type { ComplianceState } from "@/types"

export const useNotifications = defineStore("notifications", {
	state: () => ({
		unread: 0,
		items: [] as NotificationLog[],
		users: {} as UserInfo,
		states: {} as Record<string, ComplianceState>, // Compliance Event → its new state
		loading: false,
		failed: false,
	}),
	actions: {
		async refreshCount(user: string) {
			try {
				this.unread = await notificationApi.unreadCount(user)
			} catch {
				// The bell is a convenience; a failed count leaves the last known value.
			}
		},
		async load() {
			this.loading = true
			this.failed = false
			try {
				const got = await notificationApi.list()
				this.items = got.notification_logs
				this.users = got.user_info ?? {}
				this.loadStates()
				// The list holds the newest 20; only a short list gives an exact unread count.
				if (this.items.length < 20) this.unread = this.items.filter((n) => !n.read).length
			} catch {
				this.failed = true
			} finally {
				this.loading = false
			}
		},
		async loadStates() {
			const names = this.items
				.filter(
					(n) => n.source_doctype === "Compliance Event" && n.source_name && !this.states[n.source_name],
				)
				.map((n) => n.source_name as string)
			if (!names.length) return
			try {
				for (const e of await notificationApi.eventStates(names)) this.states[e.name] = e.state_after
			} catch {
				// Without the states the dots show unread or read, as for other notifications.
			}
		},
		async markAllRead() {
			await notificationApi.markAllRead()
			this.items = this.items.map((n) => ({ ...n, read: 1 as const }))
			this.unread = 0
		},
		async markRead(log: NotificationLog) {
			if (log.read) return
			await notificationApi.markRead(log.name)
			log.read = 1
			this.unread = Math.max(0, this.unread - 1)
		},
	},
})
