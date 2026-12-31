<template>
	<!-- The composer (boards 176, 21): Enter sends, Shift+Enter adds a line; the model picker; Stop while answering. -->
	<div class="shrink-0 border-t border-vecto-line px-3.5 pb-2.5 pt-2.5" data-part="vecto.chat.input">
		<!-- Company models wait for midnight; a question to an own key still goes (board 128). -->
		<ChatLimitBanner v-if="ready && chat.limitReached && !chat.chosenOwn" />
		<p v-if="chat.sendError" role="alert" class="pb-2 text-meta text-vecto-danger-ink">
			{{ chat.sendError }}
		</p>
		<div
			class="flex flex-col rounded-4 border border-vecto-line bg-vecto-raised focus-within:border-vecto-line-strong"
		>
			<Textarea
				ref="input"
				v-model="text"
				variant="ghost"
				:rows="2"
				:disabled="!ready"
				:aria-label="__('Message Vecto AI')"
				:placeholder="ready ? __('Ask Vecto AI…') : __('Vecto AI isn\'t set up yet')"
				class="resize-none"
				@keydown.enter.exact.prevent="submit"
			/>
			<div class="flex items-center gap-2 px-2 pb-2">
				<Dropdown v-if="groups.length" :options="modelOptions" side="top" align="start">
					<Button
						variant="ghost"
						size="sm"
						:label="chat.modelTitle(chat.chosenModel)"
						icon-right="lucide-chevron-down"
						:aria-label="__('Model: {0}', [chat.modelTitle(chat.chosenModel)])"
						data-part="vecto.chat.model"
					/>
					<template #group-label="{ group }">
						<span class="flex w-full items-center justify-between gap-4">
							<span>{{ group.group }}</span>
							<span class="font-normal">{{ noteOf(group.group) }}</span>
						</span>
					</template>
					<template #item-label="{ item }">
						<span class="flex items-center gap-1.5" data-part="vecto.chat.model.option">
							<span class="truncate">{{ item.label }}</span>
							<span
								v-if="item.tag"
								class="rounded-2 border border-vecto-line px-1 text-label text-vecto-ink-muted"
							>
								{{ __(String(item.tag)) }}
							</span>
						</span>
					</template>
				</Dropdown>
				<span v-else-if="ready" class="px-1.5 text-meta text-vecto-ink-muted">
					{{ chat.modelTitle(chat.chosenModel) }}
				</span>
				<span class="flex-1" />
				<Button
					v-if="answer"
					:label="__('Stop')"
					data-part="vecto.chat.stop"
					@click="chat.stop(answer)"
				>
					<template #prefix><VIcon name="stop" :size="12" :stroke-width="2.4" /></template>
				</Button>
				<Button
					v-else
					variant="solid"
					:label="__('Send')"
					:disabled="
						!ready || !text.trim() || chat.sending || chat.loading || !!chat.failedOpen || held
					"
					:loading="chat.sending"
					data-part="vecto.chat.send"
					@click="submit"
				/>
			</div>
		</div>
		<div class="flex items-start gap-3 pt-1.5 text-label text-vecto-ink-muted">
			<span class="flex-1">{{ __("Answers can be wrong. Check before you confirm.") }}</span>
			<span v-if="chat.status?.ready" data-part="vecto.chat.tokens">
				{{ __("Today {0} tokens", [tokens]) }}
			</span>
		</div>
	</div>
</template>

<script setup lang="ts">
import { computed, ref } from "vue"
import { Button, Dropdown, Textarea } from "frappe-ui"
import VIcon from "@/components/VIcon.vue"
import ChatLimitBanner from "@/components/chat/ChatLimitBanner.vue"
import { pickerGroups } from "@/chat"
import { useChat } from "@/stores/chat"
import { __ } from "@/translate"

const emit = defineEmits<{ send: [text: string] }>()
const chat = useChat()
const text = ref("")
const input = ref<{ focus?: () => void } | null>(null)
const ready = computed(() => !!chat.status?.ready)
const groups = computed(() => pickerGroups(chat.status, chat.chosenModel))
const answer = computed(
	() => chat.messages.find((m) => m.role === "assistant" && m.status === "streaming")?.name ?? null,
)
const tokens = computed(() => new Intl.NumberFormat().format(chat.status?.tokens_today ?? 0))
const modelOptions = computed(() =>
	groups.value.map((g) => ({
		group: g.group,
		options: g.rows.map((r) => ({
			label: r.label,
			tag: r.tag,
			description: r.description,
			selected: r.selected,
			disabled: r.disabled,
			onClick: () => (chat.model = r.name),
		})),
	})),
)
const noteOf = (group: string) => groups.value.find((g) => g.group === group)?.note ?? ""

// Company questions wait for midnight; the same question sent again with its key (an answer whose reply was lost) still
// goes: the server replays it without spending tokens.
const held = computed(() => chat.limitReached && !chat.chosenOwn && chat.pending?.text !== text.value.trim())

function submit() {
	const question = text.value.trim()
	if (!question || !ready.value || chat.sending || chat.loading || answer.value) return
	if (held.value) return // the banner says why
	emit("send", question)
}

/** The parent clears the box once the question is on its way, and fills it to edit a suggestion. */
defineExpose({
	text: () => text.value,
	clear: () => (text.value = ""),
	fill: (value: string) => {
		text.value = value
		input.value?.focus?.()
	},
})
</script>
