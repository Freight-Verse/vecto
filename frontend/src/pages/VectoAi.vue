<template>
	<!-- Vecto AI on its own page (board 21): the person's chats by day, the chat, and what it is working on. The same
	chat as the panel (one store); conversation actions are Rename and Delete only (board 129, brief 0049). -->
	<div
		class="relative flex h-full min-h-0 text-shell"
		data-part="vecto.ai.page"
		@keydown.esc="railOpen = false"
	>
		<Teleport defer to="#page-actions">
			<!-- Below the md width the chats open as a drawer over the chat. -->
			<Button
				class="md:!hidden"
				:label="__('Chats')"
				:aria-expanded="railOpen"
				aria-controls="vecto-ai-chats"
				data-part="vecto.ai.chats.toggle"
				@click="railOpen = !railOpen"
			/>
			<Button
				variant="solid"
				:label="__('New Chat')"
				:disabled="!chat.status?.ready"
				data-part="vecto.ai.new"
				@click="newChat"
			/>
		</Teleport>

		<nav
			id="vecto-ai-chats"
			class="w-60 shrink-0 flex-col border-r border-vecto-line bg-vecto-raised md:static md:flex md:shadow-none"
			:class="railOpen ? 'absolute inset-y-0 left-0 z-20 flex shadow-overlay' : 'hidden'"
			:aria-label="__('Chats')"
			data-part="vecto.ai.chats"
		>
			<div class="p-2.5">
				<TextInput
					v-model="query"
					type="search"
					:placeholder="__('Search Conversations')"
					:aria-label="__('Search Conversations')"
				>
					<template #prefix><VIcon name="search" :size="14" /></template>
				</TextInput>
			</div>
			<div class="min-h-0 flex-1 overflow-auto px-2 pb-2">
				<div
					v-if="list.loading && !list.rows.length"
					class="flex flex-col gap-2 px-2 pt-2"
					aria-busy="true"
				>
					<div v-for="i in 5" :key="i" class="h-5 animate-pulse rounded-2 bg-vecto-hover" />
				</div>
				<div v-else-if="list.error" class="flex flex-col gap-2 px-2 pt-2">
					<p role="alert" class="text-meta text-vecto-danger-ink">{{ list.error }}</p>
					<div><Button :label="__('Try Again')" @click="loadList()" /></div>
				</div>
				<p
					v-else-if="!list.rows.length"
					class="px-2 pt-2 text-meta text-vecto-ink-muted"
					data-part="vecto.ai.chats.empty"
				>
					{{ query.trim() ? __("No chats match.") : __("No chats yet. Ask Vecto AI anything.") }}
				</p>
				<section v-for="g in groups" :key="g.label" :aria-label="g.label">
					<h3 class="px-2 pb-1 pt-3 text-meta text-vecto-ink-muted">{{ g.label }}</h3>
					<div
						v-for="row in g.rows"
						:key="row.name"
						class="group relative flex items-center rounded-4 hover:bg-vecto-hover"
						:class="row.name === chat.conversation?.name ? 'bg-vecto-hover' : ''"
						data-part="vecto.ai.chat"
					>
						<span
							v-if="row.name === chat.conversation?.name"
							class="absolute -left-2 inset-y-1 w-0.5 rounded-full bg-vecto-signal"
							aria-hidden="true"
						/>
						<button
							type="button"
							class="min-w-0 flex-1 truncate rounded-4 px-2 py-1.5 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
							:aria-current="row.name === chat.conversation?.name ? 'page' : undefined"
							@click="openChat(row.name)"
						>
							{{ row.title }}
						</button>
						<Dropdown :options="menu(row)" align="end">
							<IconButton
								:label="__('Actions for {0}', [row.title])"
								:tooltip="__('Chat Actions')"
								side="left"
								class="!size-6 shrink-0 opacity-0 focus-visible:opacity-100 group-hover:opacity-100 data-[state=open]:opacity-100 [@media(hover:none)]:opacity-100"
								data-part="vecto.ai.chat.actions"
							>
								<VIcon name="more" :size="14" :stroke-width="3" />
							</IconButton>
						</Dropdown>
					</div>
				</section>
				<div v-if="list.more" class="px-2 pt-2">
					<Button
						variant="ghost"
						:label="__('Show More')"
						:loading="list.loading"
						@click="loadList(true)"
					/>
				</div>
			</div>
		</nav>

		<section class="relative flex min-w-0 flex-1 flex-col" :aria-label="__('Chat')">
			<ChatDropZone
				:enabled="!!chat.status?.ready"
				:max-bytes="chat.status?.files?.max_bytes"
				@files="(f) => composer?.addFiles(f)"
			/>
			<div class="mx-auto flex min-h-0 w-full max-w-3xl flex-1 flex-col">
				<div v-if="screen === 'loading'" class="flex-1 px-3.5 py-6" aria-busy="true">
					<div class="mx-auto size-20 animate-pulse rounded-full bg-vecto-hover" />
					<div class="mx-auto mt-4 h-4 w-40 animate-pulse rounded-2 bg-vecto-hover" />
				</div>
				<div v-else-if="screen === 'error'" class="flex flex-1 flex-col gap-3 px-3.5 py-6">
					<ErrorState :error="loadError" />
					<div class="flex gap-2">
						<Button :label="__('Try Again')" @click="retryLoad" />
						<Button v-if="chat.failedOpen" :label="__('New Chat')" @click="newChat" />
					</div>
				</div>
				<ChatNotSetUp
					v-else-if="screen === 'not-set-up'"
					:reason="chat.status?.reason || ''"
					:can-manage="!!chat.status?.can_manage"
					@settings="openSettings"
				/>
				<ChatThread v-else-if="screen === 'thread'" @retry="ask" @settings="openSettings" />
				<ChatWelcome
					v-else
					:actions="actions"
					:page-label="where.page ? where.label : null"
					@ask="(t) => composer?.send(t)"
					@start="(t) => composer?.fill(t)"
				/>
				<!-- The chat's page's suggested actions as chips (board 130); the full list is in the composer's menu. -->
				<div
					v-if="screen === 'thread' && actions.length && !chat.loading && !chat.failedOpen"
					class="flex flex-wrap gap-1.5 px-3.5 pt-2"
					data-part="vecto.ai.actions"
				>
					<Button
						v-for="a in actions.slice(0, 3)"
						:key="a.name"
						size="sm"
						:label="a.label"
						:title="a.text"
						@click="a.send === 'Send' ? composer?.send(a.text) : composer?.fill(a.text)"
					/>
				</div>
				<ChatInput
					ref="composer"
					:actions="actions"
					:can-manage="suggested.canManage.value"
					@send="ask"
					@manage="router.push('/settings/suggested-actions')"
				/>
			</div>
		</section>

		<aside
			class="hidden w-64 shrink-0 flex-col gap-5 overflow-auto border-l border-vecto-line p-3.5 xl:flex"
			:aria-label="__('Working On')"
			data-part="vecto.ai.working_on"
		>
			<section>
				<h2 class="pb-2 font-semibold">{{ __("Working On") }}</h2>
				<div
					class="rounded-4 border border-vecto-line px-3 py-2"
					data-part="vecto.ai.working_on.page"
				>
					<template v-if="working">
						<div class="truncate font-medium">{{ working.label }}</div>
						<div v-if="working.detail" class="truncate text-meta text-vecto-ink-muted">
							{{ working.detail }}
						</div>
					</template>
					<div v-else class="text-meta text-vecto-ink-muted">
						{{
							chat.conversation
								? __("Asked here, on the Vecto AI page.")
								: __("Open a chat, or ask Vecto AI about any page.")
						}}
					</div>
				</div>
			</section>
			<section v-if="tools.length" data-part="vecto.ai.working_on.tools">
				<h2 class="pb-2 font-semibold">{{ __("Tools") }}</h2>
				<ul class="flex flex-col gap-1.5">
					<li v-for="t in tools" :key="t.tool" class="flex items-center gap-2">
						<code class="min-w-0 flex-1 truncate text-meta text-vecto-ink-secondary">{{
							t.tool
						}}</code>
						<span
							class="shrink-0 rounded-3 border px-1.5 text-label"
							:class="
								t.use === 'confirm'
									? 'border-vecto-warning bg-vecto-warning-tint text-vecto-warning-ink'
									: t.use === 'failed'
										? 'border-vecto-line text-vecto-danger-ink'
										: 'border-vecto-line text-vecto-ink-secondary'
							"
						>
							{{
								t.use === "confirm"
									? __("Confirm")
									: t.use === "failed"
										? __("Failed")
										: __("Read")
							}}
						</span>
					</li>
				</ul>
			</section>
			<p class="text-meta text-vecto-ink-muted">
				{{ __("You see a preview before anything changes. Every action is in the AI Audit Log.") }}
			</p>
		</aside>

		<WritePreviewDialog
			v-if="renaming"
			v-model:open="renameOpen"
			method="vecto.api.chat.rename"
			:args="{ name: renaming.name, title: newTitle.trim() }"
			:title="__('Rename Chat')"
			:confirm-label="__('Rename')"
			:disabled="!newTitle.trim()"
			:pin="() => ({ title: newTitle.trim() })"
			:label="() => __('Title')"
			:show="
				(_f: string, _v: unknown, side?: 'from' | 'to') =>
					side === 'from' ? renaming?.title || '—' : newTitle.trim() || '—'
			"
			@done="renamed"
		>
			<TextInput
				v-model="newTitle"
				:aria-label="__('Title')"
				:placeholder="__('Title')"
				maxlength="140"
			/>
		</WritePreviewDialog>
		<WritePreviewDialog
			v-if="deleting"
			v-model:open="deleteOpen"
			method="vecto.api.chat.delete"
			:args="{ name: deleting.name }"
			:title="__('Delete Chat')"
			:subtitle="deleting.title"
			:confirm-label="__('Delete Chat')"
			:label="(f: string) => (f === 'title' ? __('Title') : f)"
			:show="(_f: string, v: unknown) => String(v ?? '—')"
			@done="deleted"
		>
			<template #preview>
				<p class="text-meta text-vecto-ink-secondary">
					{{
						__(
							"The chat and its messages are deleted for good. The AI Audit Log keeps its tool calls.",
						)
					}}
				</p>
			</template>
		</WritePreviewDialog>
	</div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue"
import { useRoute, useRouter } from "vue-router"
import { Button, Dropdown, TextInput, toast } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import IconButton from "@/components/IconButton.vue"
import VIcon from "@/components/VIcon.vue"
import { actionPageOf, fillActions, takeDraft, useSuggestedActions, type ActionPage } from "@/aiActions"
import ChatDropZone from "@/components/chat/ChatDropZone.vue"
import ChatInput from "@/components/chat/ChatInput.vue"
import type { FilePart } from "@/chatFiles"
import ChatNotSetUp from "@/components/chat/ChatNotSetUp.vue"
import ChatThread from "@/components/chat/ChatThread.vue"
import ChatWelcome from "@/components/chat/ChatWelcome.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { ApiError, get } from "@/api"
import { chatGroups, siteStamp, toolsUsed, type Conversation, type ConversationRow } from "@/chat"
import { useRecordTitle } from "@/recordTitle"
import { useChat } from "@/stores/chat"
import { __ } from "@/translate"

const router = useRouter()
const route = useRoute()
const chat = useChat()
const composer = ref<InstanceType<typeof ChatInput> | null>(null)
// Try in Chat (Settings → Suggested Actions) when the panel is locked closed: the question goes in this box, unsent.
watch(
	() => [chat.composerDraft, composer.value] as const,
	([text, box]) => {
		if (text !== null && box) void takeDraft(chat, box, (m) => toast.error(m))
	},
	{ immediate: true },
)

const screen = computed(() => {
	if (!chat.status) return chat.statusError ? "error" : "loading"
	if (!chat.status.ready) return "not-set-up"
	if (chat.error) return "error"
	if (chat.conversation || chat.loading) return "thread"
	return "welcome"
})
const loadError = computed(
	() =>
		new ApiError([
			{ code: "LOAD_FAILED", message: chat.statusError || chat.error || __("Couldn't load Vecto AI.") },
		]),
)
// The breadcrumb: Vecto AI / the open chat's title (board 21).
useRecordTitle(
	computed(() => chat.conversation?.title),
	() => route.path, // the page's own URL or a Space URL
)

// --- the chats ---------------------------------------------------------------------------------------------------
const query = ref("")
const list = reactive({
	rows: [] as ConversationRow[],
	loading: false,
	error: null as string | null,
	more: false,
})
let cursor: string | null = null
let ticket = 0
const groups = computed(() => chatGroups(list.rows))

/** The list's offset cursor moves with rows added or removed here, so Show More neither skips nor repeats a chat. */
function shiftCursor(by: number) {
	if (cursor !== null) cursor = String(Math.max(0, Number(cursor) + by))
}

let readingMore = false
/** After a change made here: a list read still on its way was read before it, so it would undo the change (bring a
 * deleted chat back, or the old title). Drop it and read again, from the cursor as the change left it. */
function changed() {
	if (list.loading) void loadList(readingMore)
}

async function loadList(more = false) {
	const mine = ++ticket // a later search, refresh or change wins over a slower earlier read
	readingMore = more
	list.loading = true
	list.error = null
	try {
		const page = await get<{ items: ConversationRow[]; next_cursor: string | null; has_more: boolean }>(
			"vecto.api.chat.conversations",
			{ query: query.value.trim() || undefined, cursor: more ? cursor : undefined, limit: 30 },
		)
		if (mine !== ticket) return
		list.rows = more
			? [...list.rows, ...page.items.filter((r) => !list.rows.some((x) => x.name === r.name))]
			: page.items
		cursor = page.next_cursor
		list.more = page.has_more
	} catch (e) {
		if (mine === ticket) list.error = e instanceof Error ? e.message : String(e)
	} finally {
		if (mine === ticket) list.loading = false
	}
}

let typing: ReturnType<typeof setTimeout> | undefined
watch(query, () => {
	// Show More belongs to the search shown: until the new one is read, there's no page to add to it.
	cursor = null
	list.more = false
	clearTimeout(typing)
	typing = setTimeout(() => void loadList(), 250)
})
// A question the server took moves its chat to the top (a new chat joins the list), and so does a chat whose answer
// just finished: here, rather than by reading page one again, which would drop the pages loaded with Show More. This
// follows every send, also one that finished after the person opened another chat. Opening a chat changes nothing.
function toTop(name: string) {
	// A search shows what the server matched, in its order: read it again rather than guess.
	if (query.value.trim()) return void loadList()
	const known = list.rows.find((r) => r.name === name)
	const c = chat.conversation?.name === name ? chat.conversation : null
	const row = known ?? { name, title: c?.title ?? "", last_message_at: null, model: c?.model ?? null }
	if (!known) shiftCursor(1)
	list.rows = [{ ...row, last_message_at: siteStamp() }, ...list.rows.filter((r) => r.name !== name)]
	changed()
	if (!known) void savedTitle(name)
}
/** A new chat's title as the server saved it (shortened from the question), read as its owner. */
let titleRead = 0 // a rename made meanwhile wins over a title read before it
async function savedTitle(name: string) {
	const mine = ++titleRead
	try {
		const saved = await get<Conversation>("vecto.api.chat.conversation", { name })
		if (mine !== titleRead || saved?.name !== name) return
		for (const r of list.rows) if (r.name === name) r.title = saved.title
		if (chat.conversation?.name === name) chat.conversation.title = saved.title
	} catch {
		// The question's text stays as its title until the list is read again.
	}
}
watch(
	() => chat.lastSent?.count,
	() => chat.lastSent && toTop(chat.lastSent.conversation),
)
watch(
	() => [chat.conversation?.name, chat.answering] as const,
	([name, answering], before) => {
		if (name && before?.[1] && !answering && before[0] === name) toTop(name)
	},
)
const railOpen = ref(false)
function openChat(name: string) {
	railOpen.value = false
	// The open chat stays as it is: opening it again would drop a question's retry, sent without a clear answer.
	// After a switch that failed it opens again, to leave the error; while another is opening, it wins over that one.
	if (chat.conversation?.name !== name || chat.loading || chat.failedOpen || chat.error)
		void chat.open(name)
}
let askedHere = false // a question from this page's composer is on its way
// A draft belongs to the chat it was typed in: any switch (the rail, Recent on the welcome, New Chat, deleting the
// open chat) clears it, except to the chat that a question asked here has just started.
watch(
	() => chat.conversation?.name ?? null,
	(name, before) => {
		if (name === before) return
		const sent = chat.lastSent
		if (askedHere && before === null && name && sent?.started && name === sent.conversation) return
		composer.value?.clear()
	},
)

function menu(row: ConversationRow) {
	return [
		{ label: __("Rename"), icon: "lucide-pencil", onClick: () => startRename(row) },
		{
			label: __("Delete"),
			icon: "lucide-trash-2",
			theme: "red" as const,
			onClick: () => startDelete(row),
		},
	]
}

// --- rename and delete (each with a preview, board 129) ----------------------------------------------------------
const renaming = ref<ConversationRow | null>(null)
const renameOpen = ref(false)
const newTitle = ref("")
const deleting = ref<ConversationRow | null>(null)
const deleteOpen = ref(false)

function startRename(row: ConversationRow) {
	renaming.value = row
	newTitle.value = row.title
	renameOpen.value = true
}
function startDelete(row: ConversationRow) {
	deleting.value = row
	deleteOpen.value = true
}
function renamed() {
	titleRead++
	const row = renaming.value
	const title = newTitle.value.trim()
	if (row && chat.conversation?.name === row.name) chat.conversation.title = title
	if (row) {
		for (const r of list.rows) if (r.name === row.name) r.title = title
		chat.recentChanged(row.name, title)
	}
	// During a search the new title may no longer match: the server decides, so read the search again.
	if (query.value.trim()) void loadList()
	else changed()
}
function deleted() {
	const row = deleting.value
	if (row && chat.conversation?.name === row.name) chat.newChat()
	if (row) {
		chat.recentChanged(row.name, null)
		if (list.rows.some((r) => r.name === row.name)) shiftCursor(-1)
		list.rows = list.rows.filter((r) => r.name !== row.name)
	}
	changed()
}

// --- the chat ----------------------------------------------------------------------------------------------------
const working = computed(() => {
	const page = (chat.conversation?.page_context ?? {}) as Record<string, unknown>
	const label = typeof page.label === "string" ? page.label : ""
	if (!label) return null
	return { label, detail: typeof page.doctype === "string" ? page.doctype : "" }
})
const tools = computed(() => toolsUsed(chat.messages))
// Suggested actions for the page the chat is about (brief 0051); a chat started here, or none open, gets Home's.
const where = computed<ActionPage>(() => {
	const page = actionPageOf(chat.conversation?.page_context)
	return page.page ? page : { page: "home", record: null, label: null }
})
const suggested = useSuggestedActions(
	where,
	computed(() => !!chat.status?.ready),
)
// While another chat opens, the last one's record-specific actions would be offered for it: none until it opens.
const actions = computed(() =>
	chat.loading || chat.failedOpen
		? []
		: fillActions(suggested.actions.value, where.value, suggested.view.value),
)

onMounted(() => {
	chat.start()
	void chat.loadStatus()
	void chat.loadRecent()
	void loadList()
})

function newChat() {
	chat.newChat()
	composer.value?.clear() // also when no chat was open
}

function retryLoad() {
	const failed = chat.failedOpen ?? chat.conversation?.name
	if (chat.error && failed) void chat.open(failed)
	else if (chat.error) chat.newChat()
	else void chat.loadStatus()
}

async function ask(question: string, files: FilePart[] = []) {
	// No page context from here: a chat started on a page keeps the page it was about.
	askedHere = true
	try {
		if ((await chat.send(question, null, files)) && composer.value?.text().trim() === question.trim())
			composer.value?.clear()
	} finally {
		askedHere = false
	}
}

function openSettings() {
	void router.push("/settings/vecto")
}
</script>
