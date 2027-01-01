<template>
	<!-- region: chat (canvas board 04). Resizable from its left edge; overlays the content below 1366 px. -->
	<aside
		id="chat"
		:aria-label="__('Vecto AI')"
		:style="fullScreen ? undefined : { width: `${width}px` }"
		:class="
			fullScreen
				? 'fixed inset-0 z-40'
				: overlay
					? 'absolute inset-y-0 right-0 z-30 max-w-full shadow-overlay'
					: 'relative shrink-0'
		"
		class="flex flex-col border-l border-vecto-line bg-vecto-raised"
	>
		<div
			v-if="!fullScreen && !locked.width"
			role="separator"
			aria-orientation="vertical"
			:aria-label="__('Resize Panel')"
			:title="__('Drag to Resize')"
			tabindex="0"
			:aria-valuenow="width"
			:aria-valuemin="PANEL_WIDTH.min"
			:aria-valuemax="PANEL_WIDTH.max"
			class="absolute -left-1 inset-y-0 z-10 w-1.5 cursor-col-resize focus-visible:bg-vecto-signal"
			@pointerdown="startResize"
			@keydown.left.prevent="emit('resize', width + 16)"
			@keydown.right.prevent="emit('resize', width - 16)"
		/>
		<div class="flex h-10 shrink-0 items-center gap-1.5 border-b border-vecto-line pl-3.5 pr-2">
			<!-- The mark shows once: the welcome has the large one (board 176). -->
			<VectoSparkle v-if="screen !== 'welcome'" :size="14" />
			<span class="flex-1 font-semibold">{{ __("Vecto AI") }}</span>
			<IconButton
				v-if="screen === 'thread'"
				:label="__('New Chat')"
				data-part="vecto.chat.new"
				@click="chat.newChat()"
			>
				<VIcon name="plus" :size="14" :stroke-width="2" />
			</IconButton>
			<IconButton
				:label="fullScreen ? __('Exit Full Screen') : __('Full Screen')"
				:pressed="fullScreen"
				:locked="locked.fullScreen"
				:locked-tip="__('Full Screen · Set by {0} Role', [lockedBy])"
				@click="emit('toggle-full-screen')"
			>
				<VIcon name="expand" :size="14" :stroke-width="2" />
			</IconButton>
			<IconButton
				v-if="!locked.open"
				:label="__('Close Vecto AI')"
				:tooltip="__('Close (Esc)')"
				@click="emit('close')"
			>
				<VIcon name="close" :size="14" :stroke-width="2" />
			</IconButton>
		</div>
		<div v-if="screen === 'loading'" class="flex-1 px-3.5 py-6" aria-busy="true">
			<div class="mx-auto size-20 animate-pulse rounded-full bg-vecto-hover" />
			<div class="mx-auto mt-4 h-4 w-40 animate-pulse rounded-2 bg-vecto-hover" />
		</div>
		<div v-else-if="screen === 'error'" class="flex flex-1 flex-col gap-3 px-3.5 py-6">
			<ErrorState :error="loadError" />
			<div class="flex gap-2">
				<Button :label="__('Try Again')" @click="retryLoad" />
				<!-- A chat that was deleted or can't be opened: start another instead. -->
				<Button
					v-if="chat.failedOpen"
					:label="__('New Chat')"
					data-part="vecto.chat.error.new"
					@click="chat.newChat()"
				/>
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
			:page-label="pageLabel"
			@ask="(t) => composer?.send(t)"
			@start="(t) => composer?.fill(t)"
		/>
		<ChatInput
			ref="composer"
			:actions="actions"
			:can-manage="canManage"
			@send="ask"
			@manage="manageActions"
		/>
		<ChatDropZone
			:enabled="!!chat.status?.ready"
			:max-bytes="chat.status?.files?.max_bytes"
			@files="(f) => composer?.addFiles(f)"
		/>
	</aside>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue"
import { useRoute, useRouter } from "vue-router"
import { Button, toast } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import IconButton from "@/components/IconButton.vue"
import VIcon from "@/components/VIcon.vue"
import VectoSparkle from "@/components/VectoSparkle.vue"
import ChatDropZone from "@/components/chat/ChatDropZone.vue"
import ChatInput from "@/components/chat/ChatInput.vue"
import type { FilePart } from "@/chatFiles"
import ChatNotSetUp from "@/components/chat/ChatNotSetUp.vue"
import ChatThread from "@/components/chat/ChatThread.vue"
import ChatWelcome from "@/components/chat/ChatWelcome.vue"
import { ApiError } from "@/api"
import { PANEL_WIDTH } from "@/layoutSync"
import { fillActions, takeDraft, useSuggestedActions, type ActionPage } from "@/aiActions"
import { promptPage } from "@/assistant"
import { pageContext } from "@/chat"
import { navFor, navItems } from "@/navigation"
import { useChat } from "@/stores/chat"
import { useSpace } from "@/stores/space"
import { recordTitle } from "@/recordTitle"
import { __ } from "@/translate"

const props = defineProps<{
	width: number
	fullScreen: boolean
	overlay: boolean
	locked: { open: boolean; fullScreen: boolean; width: boolean }
	lockedBy: string
}>()
const emit = defineEmits<{ resize: [width: number]; close: []; "toggle-full-screen": [] }>()

const route = useRoute()
const router = useRouter()
const space = useSpace()
const chat = useChat()
const composer = ref<InstanceType<typeof ChatInput> | null>(null)

// Which screen the panel shows: the welcome, a chat, or why chat isn't on for this person.
const screen = computed(() => {
	if (!chat.status) return chat.statusError ? "error" : "loading"
	if (!chat.status.ready) return "not-set-up"
	if (chat.error) return "error"
	if (chat.conversation || chat.loading) return "thread"
	return "welcome"
})
const pageLabel = computed(() =>
	route?.path ? (navFor(route.path, navItems(space.space))?.label ?? null) : null,
)
// This page's suggested actions (brief 0051). A record page's questions name the record: its ID from the address,
// its title from the breadcrumb; a list's name its page.
const where = computed<ActionPage>(() => {
	const context = pageContext(route?.name ? String(route.name) : null, route?.params ?? {}, null)
	const record = typeof context.record === "string" ? context.record : null
	const title = recordTitle.value?.path === route?.path ? recordTitle.value?.title : null
	return {
		page: promptPage(route?.name ? String(route.name) : null, route?.params ?? {}, space.space?.pages),
		record,
		label: record ? (title ?? null) : pageLabel.value,
	}
})
const suggested = useSuggestedActions(
	where,
	computed(() => !!chat.status?.ready),
)
const actions = computed(() => fillActions(suggested.actions.value, where.value, suggested.view.value))
const canManage = suggested.canManage

const loadError = computed(
	() =>
		new ApiError([
			{ code: "LOAD_FAILED", message: chat.statusError || chat.error || __("Couldn't load Vecto AI.") },
		]),
)

onMounted(() => {
	chat.start()
	void chat.loadStatus()
	void chat.loadRecent()
})

function retryLoad() {
	const failed = chat.failedOpen ?? chat.conversation?.name
	if (chat.error && failed) void chat.open(failed)
	else if (chat.error) chat.newChat()
	else void chat.loadStatus()
}

async function ask(question: string, files: FilePart[] = []) {
	const record = recordTitle.value?.path === route?.path ? recordTitle.value.title : null
	// The page as the actions read it: a Space address (`space-page`) is saved as its page, so the Vecto AI page
	// offers that page's actions when the chat is opened there.
	const context = {
		...pageContext(
			route?.name ? String(route.name) : null,
			route?.params ?? {},
			record ?? pageLabel.value,
		),
		route: where.value.page,
	}
	// Clear only the question sent: a draft typed while it was on its way stays.
	if ((await chat.send(question, context, files)) && composer.value?.text().trim() === question.trim())
		composer.value?.clear()
}

// Try in Chat (Settings → Suggested Actions): the question goes in the box, nothing is sent.
watch(
	() => [chat.composerDraft, composer.value] as const,
	([text, box]) => {
		if (text !== null && box) void takeDraft(chat, box, (m) => toast.error(m))
	},
	{ immediate: true },
)

function manageActions() {
	void router.push("/settings/suggested-actions")
}

function openSettings() {
	void router.push("/settings/vecto")
}

function startResize(event: PointerEvent) {
	const startX = event.clientX
	const startWidth = props.width
	const target = event.currentTarget as HTMLElement
	target.setPointerCapture(event.pointerId)
	const move = (e: PointerEvent) => emit("resize", startWidth - (e.clientX - startX))
	const end = () => {
		target.removeEventListener("pointermove", move)
		target.removeEventListener("pointerup", end)
		target.removeEventListener("pointercancel", end)
	}
	target.addEventListener("pointermove", move)
	target.addEventListener("pointerup", end)
	target.addEventListener("pointercancel", end)
}
</script>
