<template>
	<!-- The welcome (board 176): the mark once, what Vecto AI can do, this page's suggested actions (brief 0051),
	recent chats. An action set to Send asks in a new chat; Fill In, and a capability, start it in the composer. -->
	<div class="min-h-0 flex-1 overflow-auto px-3.5 py-6" data-part="vecto.chat.welcome">
		<div class="flex flex-col items-center gap-2 pb-5 text-center">
			<AiMark :size="84" animate />
			<h2 class="pt-2 text-lg font-semibold">{{ greeting }}</h2>
			<p class="text-vecto-ink-secondary">
				{{ __("Ask about loads, carriers and customers.") }}<br />
				{{ __("Nothing changes until you confirm.") }}
			</p>
		</div>
		<ul class="grid grid-cols-2 gap-2 pb-5" :aria-label="__('What Vecto AI Can Do')">
			<li v-for="c in capabilities" :key="c.label">
				<button
					type="button"
					class="flex h-10 w-full items-center gap-2 rounded-4 border border-vecto-line px-3 text-left hover:bg-vecto-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
					:title="c.tip"
					@click="emit('start', c.start)"
				>
					<VIcon :name="c.icon" :size="14" :stroke-width="2" class="text-vecto-ink-secondary" />
					<span class="font-medium">{{ c.label }}</span>
				</button>
			</li>
		</ul>
		<section v-if="actions.length" aria-labelledby="chat-try" class="flex flex-col gap-1.5 pb-5">
			<h3 id="chat-try" class="text-meta text-vecto-ink-muted">{{ tryHeading }}</h3>
			<button
				v-for="a in actions"
				:key="a.name"
				type="button"
				class="rounded-4 border border-vecto-line px-3 py-2 text-left hover:bg-vecto-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
				data-part="vecto.chat.welcome.prompt"
				@click="a.send === 'Send' ? emit('ask', a.text) : emit('start', a.text)"
			>
				{{ a.text }}
			</button>
		</section>
		<section v-if="chat.recent.length" aria-labelledby="chat-recent" class="flex flex-col gap-0.5">
			<h3 id="chat-recent" class="pb-1 text-meta text-vecto-ink-muted">{{ __("Recent") }}</h3>
			<button
				v-for="c in chat.recent"
				:key="c.name"
				type="button"
				class="flex items-center gap-3 rounded-4 px-2 py-1.5 text-left hover:bg-vecto-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
				data-part="vecto.chat.welcome.recent"
				@click="chat.open(c.name)"
			>
				<span class="min-w-0 flex-1 truncate">{{ c.title }}</span>
				<span class="shrink-0 text-meta text-vecto-ink-muted">{{
					recentDay(c.last_message_at)
				}}</span>
			</button>
		</section>
	</div>
</template>

<script setup lang="ts">
import { computed } from "vue"
import AiMark from "./AiMark.vue"
import VIcon from "@/components/VIcon.vue"
import type { FilledAction } from "@/aiActions"
import { recentDay } from "@/chat"
import { useChat } from "@/stores/chat"
import { useSession } from "@/stores/session"
import type { IconName } from "@/icons"
import { __ } from "@/translate"

const props = defineProps<{ actions: FilledAction[]; pageLabel: string | null }>()
const emit = defineEmits<{ ask: [question: string]; start: [text: string] }>()
const chat = useChat()
const session = useSession()

const greeting = computed(() => {
	const first = (session.boot?.full_name || "").trim().split(/\s+/)[0]
	return first && !first.includes("@") ? __("Hi {0}", [first]) : __("Hi")
})
const tryHeading = computed(() => (props.pageLabel ? __("Try on {0}", [props.pageLabel]) : __("Try")))
const capabilities: { label: string; icon: IconName; tip: string; start: string }[] = [
	{ label: __("Find"), icon: "find", tip: __("Find loads, carriers and customers"), start: __("Find ") },
	{ label: __("Explain"), icon: "explain", tip: __("Explain a record or a number"), start: __("Explain ") },
	{ label: __("Draft"), icon: "draft", tip: __("Draft a message or a note"), start: __("Draft ") },
	{ label: __("Act"), icon: "check", tip: __("Propose a change you confirm"), start: __("Help me ") },
]
</script>
