<template>
	<!-- A chat (boards 21, 124, 127): the person's questions, and each answer's tools, text, preview cards and
	problems as they stream in. Follows new text while the person is at the bottom. -->
	<div
		ref="scroller"
		class="min-h-0 flex-1 overflow-auto px-3.5 py-3"
		role="log"
		aria-live="polite"
		:aria-busy="chat.answering"
		data-part="vecto.chat.thread"
		@scroll="atBottom = nearBottom()"
	>
		<div class="flex flex-col gap-3">
			<template v-for="row in rows" :key="row.kind === 'message' ? row.message.name : row.key">
				<p v-if="row.kind === 'switched'" class="text-center text-meta text-vecto-ink-muted">
					{{ __("Switched to {0}. New messages use it.", [row.model]) }}
				</p>
				<div
					v-else-if="row.message.role === 'user'"
					class="flex max-w-[85%] flex-col items-end gap-1.5 self-end"
					data-part="vecto.chat.question"
				>
					<!-- The files sent with it (board 130): each opens in a new tab, for its owner only. -->
					<ul
						v-if="filesOf(row.message).length"
						class="flex flex-wrap justify-end gap-1.5"
						:aria-label="__('Attached Files')"
					>
						<li
							v-for="f in filesOf(row.message)"
							:key="f.file"
							data-part="vecto.chat.question.file"
						>
							<component
								:is="f.url ? 'a' : 'span'"
								:href="f.url || undefined"
								:target="f.url ? '_blank' : undefined"
								:rel="f.url ? 'noopener' : undefined"
								class="flex items-center gap-1.5 rounded-3 border border-vecto-line bg-vecto-raised px-2 py-1 text-meta text-vecto-ink hover:bg-vecto-hover"
							>
								<VIcon name="file" :size="12" :stroke-width="2" />
								<span class="max-w-56 truncate">{{ f.file_name }}</span>
								<span class="text-label text-vecto-ink-muted">{{ fileSize(f.size) }}</span>
							</component>
						</li>
					</ul>
					<div class="whitespace-pre-wrap break-words rounded-4 bg-vecto-hover px-3 py-1.5">
						{{ row.message.content }}
					</div>
				</div>
				<article
					v-else
					class="flex flex-col gap-2"
					:aria-label="__('Vecto AI')"
					data-part="vecto.chat.answer"
				>
					<template v-for="block in blocks(row.message.parts)" :key="block.key">
						<ToolSteps
							v-if="block.kind === 'steps'"
							:steps="block.steps"
							:streaming="row.message.status === 'streaming'"
							:message="row.message.name"
						/>
						<ChatText v-else-if="block.kind === 'text'" :text="block.text" />
						<PreviewCard
							v-else-if="block.kind === 'preview'"
							:part="block.part"
							:state="chat.card(row.message.name, block.index)"
							@confirm="chat.confirmCard(row.message, block.index)"
							@cancel="chat.cancelCard(row.message, block.index)"
						/>
						<ReportCard
							v-else-if="block.kind === 'report'"
							:part="block.part"
							:conversation="chat.conversation?.name ?? null"
							:message="row.message.name"
							:chat-title="chat.conversation?.title ?? null"
						/>
						<p
							v-else-if="block.kind === 'notice'"
							class="text-meta text-vecto-ink-muted"
							data-part="vecto.chat.notice"
						>
							{{ block.text }}
						</p>
						<ChatProblem
							v-else
							:part="block.part"
							:can-manage="!!chat.status?.can_manage"
							:can-retry="!!row.question && isLast(row.message)"
							:busy="chat.sending || chat.answering"
							@retry="emit('retry', row.question!)"
							@settings="emit('settings')"
						/>
					</template>
					<div
						v-if="row.message.status === 'streaming' && !row.message.parts.length"
						class="flex items-center gap-2 text-meta text-vecto-ink-muted"
						role="status"
					>
						<AiMark :size="20" animate />
						{{ __("Thinking…") }}
					</div>
					<p v-if="row.message.status === 'stopped'" class="text-meta text-vecto-ink-muted">
						{{ __("Stopped. What was written so far stays.") }}
					</p>
					<div
						v-if="row.message.status !== 'streaming'"
						class="flex items-center gap-1.5 text-label text-vecto-ink-muted"
					>
						<VectoSparkle :size="10" />
						<span class="flex-1">{{ footer(row.message) }}</span>
						<IconButton
							v-if="row.message.content"
							:label="__('Copy Answer')"
							@click="copy(row.message.content)"
						>
							<VIcon name="copy" :size="12" :stroke-width="2" />
						</IconButton>
					</div>
				</article>
			</template>
		</div>
	</div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue"
import { toast } from "frappe-ui"
import AiMark from "./AiMark.vue"
import ChatText from "./ChatText.vue"
import ChatProblem from "./ChatProblem.vue"
import ReportCard from "./ReportCard.vue"
import PreviewCard from "./PreviewCard.vue"
import ToolSteps from "./ToolSteps.vue"
import IconButton from "@/components/IconButton.vue"
import VIcon from "@/components/VIcon.vue"
import VectoSparkle from "@/components/VectoSparkle.vue"
import { blocks, threadRows, type ChatMessage } from "@/chat"
import { fileSize, sentFiles } from "@/chatFiles"
import { useChat } from "@/stores/chat"
import { __ } from "@/translate"

const emit = defineEmits<{ retry: [question: string]; settings: [] }>()
const chat = useChat()
const rows = computed(() => threadRows(chat.messages, (m) => chat.modelTitle(m)))
const filesOf = (m: ChatMessage) => sentFiles(m.parts)
const scroller = ref<HTMLElement | null>(null)
const atBottom = ref(true)

function nearBottom() {
	const el = scroller.value
	return !el || el.scrollHeight - el.scrollTop - el.clientHeight < 48
}
// New text, a new part or a new chat: follow it if the person was at the bottom.
const growth = computed(
	() =>
		`${chat.conversation?.name}:${chat.messages.length}:${chat.messages.reduce(
			(n, m) => n + m.content.length + m.parts.length,
			0,
		)}`,
)
watch(growth, async (now, before) => {
	const switched = now.split(":")[0] !== before?.split(":")[0]
	if (!switched && !atBottom.value) return
	await nextTick()
	if (scroller.value) scroller.value.scrollTop = scroller.value.scrollHeight
	atBottom.value = true
})

function isLast(message: ChatMessage) {
	return chat.messages[chat.messages.length - 1]?.name === message.name
}
function footer(message: ChatMessage) {
	const model = chat.modelTitle(message.model)
	// The tools it ran: a live answer's count comes from its steps (the saved count arrives with a reload).
	const used = message.tool_calls || message.parts.filter((p) => p.type === "step").length
	const tools = used === 1 ? __("1 tool") : used ? __("{0} tools", [String(used)]) : ""
	return [model, tools].filter(Boolean).join(" · ")
}
async function copy(text: string) {
	try {
		await navigator.clipboard.writeText(text)
		toast.success(__("Answer copied"))
	} catch {
		toast.error(__("Couldn't copy: select the text and copy it yourself."))
	}
}
</script>
