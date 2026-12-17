import { defineStore } from "pinia"
import { notificationApi, type NotificationLog } from "@/notifications"

export const useNotifications = defineStore("notifications", {
	state: () => ({ unread: 0, items: [] as NotificationLog[], loading: false, failed: false }),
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
				this.items = await notificationApi.list()
				// The list holds the newest 20; only a short list gives an exact unread count.
				if (this.items.length < 20) this.unread = this.items.filter((n) => !n.read).length
			} catch {
				this.failed = true
			} finally {
				this.loading = false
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
