<template>
	<!-- Notifications (canvas boards 49, 166): 360 px beside the sidebar. Frappe's Notification Log; a log with a
	     body (compliance alerts) shows a bold title, the body and who checked. -->
	<div
		role="dialog"
		:aria-label="__('Notifications')"
		class="fixed top-2 z-40 w-notifications rounded-4 border border-vecto-line bg-vecto-overlay p-1 text-shell shadow-overlay"
		:style="{ left: `${left}px` }"
	>
		<div class="flex items-center justify-between px-2 pb-1.5 pt-1">
			<span class="font-semibold">{{ __("Notifications") }}</span>
			<button
				type="button"
				class="h-5.5 rounded-3 px-1.5 text-xs font-medium hover:bg-vecto-hover disabled:cursor-not-allowed disabled:opacity-50"
				:disabled="!store.unread"
				@click="store.markAllRead()"
			>
				{{ __("Mark All Read") }}
			</button>
		</div>
		<div v-if="store.loading && !store.items.length" class="space-y-2 px-2 py-2" aria-busy="true">
			<div v-for="i in 3" :key="i" class="h-2.5 animate-pulse rounded-1 bg-vecto-line" />
		</div>
		<p v-else-if="store.failed" class="px-2 py-3 text-vecto-ink-muted">
			{{ __("Couldn't load notifications.") }}
		</p>
		<EmptyState v-else-if="!store.items.length" :title="__('No Notifications')" class="!p-4" />
		<ul v-else class="max-h-96 overflow-y-auto">
			<li v-for="log in store.items" :key="log.name">
				<!-- A real link to the record: ⌘/Ctrl/middle-click and right-click open it in a new tab. -->
				<component
					:is="hrefOf(log) ? 'a' : 'button'"
					:href="hrefOf(log) || undefined"
					:type="hrefOf(log) ? undefined : 'button'"
					class="flex w-full gap-2 rounded-2 px-2 py-1.75 text-left hover:bg-vecto-hover"
					:aria-label="labelOf(log)"
					:data-part="dotTone(log, store.states) ? 'vecto.notifications.compliance' : undefined"
					@click="onClick($event, log)"
					@auxclick="store.markRead(log)"
				>
					<span
						class="mt-1.5 size-1.5 shrink-0 rounded-full"
						:class="dotClass(log)"
						aria-hidden="true"
					/>
					<span class="min-w-0 flex-1">
						<span
							class="block"
							:class="[
								log.read ? 'text-vecto-ink-secondary' : '',
								bodyOf(log) ? 'font-semibold' : '',
							]"
						>
							{{ plainText(log.subject) }}
							<span v-if="!log.read" class="sr-only">(unread)</span>
						</span>
						<span v-if="bodyOf(log)" class="block text-vecto-ink-secondary">{{
							bodyOf(log)
						}}</span>
						<span class="block text-label text-vecto-ink-muted">
							{{ metaLine(log, store.users) }}
						</span>
					</span>
				</component>
			</li>
		</ul>
	</div>
</template>

<script setup lang="ts">
import EmptyState from "@/components/EmptyState.vue"
import { useRouter } from "vue-router"
import { wantsNewTab } from "@/links"
import { TONE_DOT } from "@/list/tones"
import { dotTone, metaLine, plainText, recordLink, type NotificationLog } from "@/notifications"
import { useNotifications } from "@/stores/notifications"

defineProps<{ left: number }>()
const emit = defineEmits<{ open: [log: NotificationLog] }>()
const store = useNotifications()
const router = useRouter()

const bodyOf = (log: NotificationLog) => plainText(log.email_content ?? null)

// A compliance alert's dot is its new state's colour (board 166); others show unread or read.
function dotClass(log: NotificationLog): string {
	const tone = dotTone(log, store.states)
	if (tone) return TONE_DOT[tone]
	return log.read ? "bg-vecto-line-strong" : "bg-vecto-info"
}

// The whole row is the link: screen readers hear the title and the body.
function labelOf(log: NotificationLog): string | undefined {
	const body = bodyOf(log)
	return body ? `${plainText(log.subject)}. ${body}` : undefined
}

function hrefOf(log: NotificationLog): string | null {
	const link = recordLink(log)
	if (!link) return null
	return "spa" in link ? router.resolve(link.spa).href : link.desk
}

function onClick(event: MouseEvent, log: NotificationLog) {
	if (hrefOf(log) && wantsNewTab(event)) {
		store.markRead(log) // the browser opens the new tab itself
		return
	}
	event.preventDefault()
	emit("open", log)
}
</script>
