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
			<!-- Files going with the question (board 130): name, size, remove; a refused one says why. -->
			<ul
				v-if="files.length"
				class="flex flex-wrap gap-1.5 px-2 pt-2"
				:aria-label="__('Attached Files')"
				data-part="vecto.chat.files"
			>
				<li
					v-for="f in files"
					:key="f.id"
					class="flex max-w-full items-center gap-1.5 rounded-3 border px-2 py-1 text-meta"
					:class="
						f.state === 'refused'
							? 'border-vecto-danger bg-vecto-danger-tint text-vecto-danger-ink'
							: 'border-vecto-line text-vecto-ink'
					"
					data-part="vecto.chat.file"
				>
					<VIcon name="file" :size="12" :stroke-width="2" />
					<span class="truncate">{{ f.file_name }}</span>
					<span v-if="f.state === 'refused'" class="shrink-0">· {{ f.reason }}</span>
					<span v-else-if="f.state === 'uploading'" class="shrink-0 text-vecto-ink-muted">
						{{ __("Uploading…") }}
					</span>
					<span v-else class="shrink-0 text-label text-vecto-ink-muted">{{
						fileSize(f.size)
					}}</span>
					<button
						type="button"
						class="shrink-0 rounded-2 px-0.5 text-vecto-ink-muted hover:text-vecto-ink"
						:aria-label="__('Remove {0}', [f.file_name])"
						:title="__('Remove')"
						@click="remove(f.id)"
					>
						<VIcon name="close" :size="10" :stroke-width="2.4" />
					</button>
				</li>
			</ul>
			<p
				v-if="fileProblem"
				class="px-2 pt-1.5 text-meta text-vecto-danger-ink"
				data-part="vecto.chat.files.problem"
			>
				{{ fileProblem }}
			</p>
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
				<!-- Files (board 130): PDFs and images, uploaded now, sent with the question. -->
				<IconButton
					v-if="ready"
					:label="__('Attach Files')"
					:tooltip="__('Attach PDFs or Images')"
					data-part="vecto.chat.attach"
					@click="picker?.click()"
				>
					<VIcon name="paperclip" :size="14" :stroke-width="2" />
				</IconButton>
				<input
					ref="picker"
					type="file"
					multiple
					class="hidden"
					:accept="accept(limits)"
					data-part="vecto.chat.attach.input"
					@change="picked"
				/>
				<!-- Suggested actions (board 122): Ask, then changes (previewed first), then Manage for TMS Admins. -->
				<Dropdown
					v-if="ready && actionOptions.length"
					:options="actionOptions"
					side="top"
					align="start"
				>
					<IconButton :label="__('Suggested Actions')" data-part="vecto.chat.actions">
						<VIcon name="zap" :size="14" :stroke-width="2" />
					</IconButton>
					<template #item-label="{ item }">
						<span
							class="flex min-w-0 max-w-72 flex-col py-0.5"
							data-part="vecto.chat.actions.option"
						>
							<span class="flex items-center justify-between gap-3">
								<span class="truncate font-medium">{{ item.label }}</span>
								<span v-if="item.fillIn" class="shrink-0 text-label text-vecto-ink-muted">
									{{ __("Fills In") }}
								</span>
							</span>
							<span v-if="item.text" class="truncate text-label text-vecto-ink-muted">{{
								item.text
							}}</span>
						</span>
					</template>
				</Dropdown>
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
						!ready ||
						!text.trim() ||
						chat.sending ||
						chat.loading ||
						!!chat.failedOpen ||
						held ||
						!filesReady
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
import { computed, onBeforeUnmount, ref, watch } from "vue"
import { Button, Dropdown, Textarea } from "frappe-ui"
import IconButton from "@/components/IconButton.vue"
import VIcon from "@/components/VIcon.vue"
import ChatLimitBanner from "@/components/chat/ChatLimitBanner.vue"
import type { FilledAction } from "@/aiActions"
import { pickerGroups } from "@/chat"
import {
	DEFAULT_LIMITS,
	accept,
	fileSize,
	modelRefusal,
	refusal,
	sentInChat,
	uploadFile,
	type Attached,
	type FilePart,
} from "@/chatFiles"
import { useChat } from "@/stores/chat"
import { __ } from "@/translate"

const props = withDefaults(defineProps<{ actions?: FilledAction[]; canManage?: boolean }>(), {
	actions: () => [],
	canManage: false,
})
const emit = defineEmits<{ send: [text: string, files: FilePart[]]; manage: [] }>()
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
type ActionItem = { label: string; text?: string; fillIn?: boolean; onClick: () => void }
// Ask actions, then changes (which the chat only previews), then Manage for TMS Admins (board 122).
const actionOptions = computed(() => {
	const item = (a: FilledAction): ActionItem => ({
		label: a.label,
		text: a.text,
		fillIn: a.send === "Fill In",
		onClick: () => pick(a),
	})
	const asks = props.actions.filter((a) => a.kind !== "Change").map(item)
	const changes = props.actions.filter((a) => a.kind === "Change").map(item)
	const groups: { group: string; hideLabel?: boolean; options: ActionItem[] }[] = []
	if (asks.length) groups.push({ group: __("Ask"), options: asks })
	if (changes.length) groups.push({ group: __("Make a Change · Preview First"), options: changes })
	// Manage shows even with no actions here, so a TMS Admin can add this page's first one.
	if (props.canManage)
		groups.push({
			group: "manage",
			hideLabel: true,
			options: [{ label: __("Manage Suggested Actions"), onClick: () => emit("manage") }],
		})
	return groups
})

/** Send asks now; Fill In puts the question in the box for the person to finish (board 126's When Clicked). */
function pick(a: FilledAction) {
	if (a.send === "Fill In") {
		text.value = a.text
		input.value?.focus?.()
		return
	}
	send(a.text) // a draft in the box stays
}

const noteOf = (group: string) => groups.value.find((g) => g.group === group)?.note ?? ""

// Company questions wait for midnight; the same question sent again with its key (an answer whose reply was lost) still
// goes: the server replays it without spending tokens.
const held = computed(() => chat.limitReached && !chat.chosenOwn && chat.pending?.text !== text.value.trim())

function submit() {
	send(text.value, true)
}

// --- files (brief 0051) ---
const limits = computed(() => chat.status?.files ?? DEFAULT_LIMITS)
const files = ref<Attached[]>([])
const picker = ref<HTMLInputElement | null>(null)
let seq = 0
const kept = computed(() => files.value.filter((f) => f.state !== "refused"))
// The chat's files go with every answer, so a model that can't read them can't answer here either (brief 0051).
const fileProblem = computed(
	() => modelRefusal(chat.chosen, kept.value.length > 0, sentInChat(chat.messages) > 0) ?? "",
)
// Send waits for uploads to finish, and for refused chips to be removed (their reason shows on them).
const filesReady = computed(() => !files.value.some((f) => f.state !== "ready") && !fileProblem.value)

// New Chat or another chat opened: the files picked for the last one don't follow. Only the chat this box's own
// question just started (none → its own) keeps anything added while it was sending; opening a recent chat from the
// welcome is none → another, and drops them.
// "Its own" is what the store says the send in progress started, not a flag of this box: a send that failed leaves
// nothing behind to mistake a later open for.
watch(
	() => chat.conversation?.name ?? null,
	(now, before) => {
		const ours =
			before === null &&
			now !== null &&
			chat.sending &&
			chat.lastSent?.started === true &&
			chat.lastSent.conversation === now
		if (now !== before && !ours) files.value = []
	},
)

function picked(e: Event) {
	const input = e.target as HTMLInputElement
	addFiles(Array.from(input.files ?? []))
	input.value = "" // the same file can be picked again after it's removed
}

/** From the paperclip or the drop zone (board 131): each file is checked, then uploaded. */
function addFiles(list: File[]) {
	if (!ready.value) return
	const inChat = sentInChat(chat.messages)
	// Files past the limits make one chip that says how many, not one each: a big drop never buries the box.
	let over = 0
	for (const file of list) {
		const reason = refusal(file, limits.value, kept.value.length, inChat)
		if (
			reason &&
			files.value.filter((f) => f.state === "refused").length >= limits.value.max_per_message
		) {
			over++
			continue
		}
		const entry: Attached = {
			id: `f${++seq}`,
			file_name: file.name,
			size: file.size,
			state: reason ? "refused" : "uploading",
			...(reason ? { reason } : {}),
		}
		files.value.push(entry)
		if (!reason) void start(entry.id, file)
	}
	if (over) {
		const earlier = files.value.find((f) => f.id === "over")
		files.value = files.value.filter((f) => f.id !== "over")
		const count = over + (earlier?.count ?? 0)
		files.value.push({
			id: "over",
			file_name: __("{0} more files", [count]),
			size: 0,
			count,
			state: "refused",
			reason: __("Not added: at most {0} files a question", [limits.value.max_per_message]),
		})
	}
}

// One upload at a time: Frappe's upload keeps a file's bytes in a temporary file named after it, so two files with
// the same name sent side by side could mix their bytes.
let queue: Promise<unknown> = Promise.resolve()

function start(id: string, file: File) {
	const turn = queue.then(() => upload(id, file))
	queue = turn.catch(() => undefined)
	return turn
}

// The box closed (another page, the panel shut): files still waiting never upload, so none are left behind that
// nobody can send or remove. One already on its way finishes; the daily cleanup removes it if it isn't sent.
let closed = false
onBeforeUnmount(() => {
	closed = true
	files.value = []
})

async function upload(id: string, file: File) {
	if (closed || !files.value.some((f) => f.id === id)) return // removed, or the box closed, while it waited
	try {
		const done = await uploadFile(file, limits.value)
		update(id, { state: "ready", name: done.name, url: done.url })
	} catch (e) {
		update(id, { state: "refused", reason: (e as Error)?.message || __("The upload failed") })
	}
}

function update(id: string, values: Partial<Attached>) {
	// A chip removed while it uploaded stays removed.
	files.value = files.value.map((f) => (f.id === id ? { ...f, ...values } : f))
}

function remove(id: string) {
	files.value = files.value.filter((f) => f.id !== id)
}

function sent(): FilePart[] {
	return files.value
		.filter((f) => f.state === "ready" && f.name)
		.map((f) => ({ type: "file", file: f.name!, file_name: f.file_name, size: f.size, url: f.url }))
}

/** `withFiles`: the box's own Send takes its files; a suggested action's question goes alone. */
function send(value: string, withFiles = false) {
	const question = value.trim()
	if (!question || !ready.value || chat.sending || chat.loading || chat.failedOpen || answer.value) return
	// Company questions wait for midnight (the banner says why); a question resent with its key still goes.
	if (chat.limitReached && !chat.chosenOwn && chat.pending?.text !== question) return
	if (withFiles && !filesReady.value) return
	emit("send", question, withFiles ? sent() : [])
}

/** The parent clears the box once the question is on its way, and fills it to edit a suggestion. */
defineExpose({
	text: () => text.value,
	/** Sends through the box's own checks (ready, a chat opening, the daily limit), as a Send chip must. */
	send,
	/** After a question is on its way: the files it took go, and the text if the box still holds it. A file added or
	 * a draft typed meanwhile stays. */
	sentOff: (question: string, took: FilePart[]) => {
		const gone = new Set(took.map((f) => f.file))
		files.value = files.value.filter((f) => !f.name || !gone.has(f.name))
		if (text.value.trim() === question.trim()) text.value = ""
	},
	/** A new or another chat: the draft and its files go, so a file never lands in a chat it wasn't meant for. */
	clear: () => {
		text.value = ""
		files.value = []
	},
	addFiles,
	fill: (value: string) => {
		text.value = value
		input.value?.focus?.()
	},
})
</script>
