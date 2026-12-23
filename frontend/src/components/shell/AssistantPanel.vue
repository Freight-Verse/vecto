<template>
	<!-- region: chat (canvas board 04). Resizable from its left edge; overlays the content below 1366 px. -->
	<aside
		id="chat"
		:aria-label="__('Vecto AI Assistant')"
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
			<VectoSparkle :size="14" />
			<span class="flex-1 font-semibold">{{ __("Vecto AI Assistant") }}</span>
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
				:label="__('Close Assistant')"
				:tooltip="__('Close (Esc)')"
				@click="emit('close')"
			>
				<VIcon name="close" :size="14" :stroke-width="2" />
			</IconButton>
		</div>
		<!-- Until chat ships: sample prompts for this page, and how to use Vecto from an AI client today (MCP). -->
		<div
			class="flex min-h-0 flex-1 flex-col gap-4 overflow-auto px-3.5 py-3.5"
			data-part="vecto.assistant.preview"
		>
			<section aria-labelledby="assistant-prompts" class="flex flex-col gap-2">
				<h2 id="assistant-prompts" class="font-semibold">{{ __("Ask About This Page") }}</h2>
				<p class="text-meta text-vecto-ink-muted">
					{{ __("Chat here is on the way. Until then, copy a prompt into your AI client.") }}
				</p>
				<ul class="flex flex-col gap-1.5">
					<li v-for="prompt in prompts" :key="prompt">
						<button
							type="button"
							class="flex w-full items-start gap-2 rounded-4 border border-vecto-line px-2.5 py-2 text-left hover:bg-vecto-surface focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
							:title="__('Copy Prompt')"
							@click="copy(prompt, __('Prompt copied'))"
						>
							<VectoSparkle :size="12" class="mt-0.75 shrink-0" />
							<span class="flex-1">{{ prompt }}</span>
						</button>
					</li>
				</ul>
			</section>

			<section
				aria-labelledby="assistant-connect"
				class="flex flex-col gap-2.5 rounded-4 border border-vecto-line bg-vecto-surface px-3 py-3"
				data-part="vecto.assistant.connect"
			>
				<div class="flex items-center gap-2">
					<h2 id="assistant-connect" class="flex-1 font-semibold">
						{{ __("Use Vecto AI Today") }}
					</h2>
					<ToneBadge
						:label="assistant?.mcp_enabled ? __('MCP On') : __('MCP Off')"
						:tone="assistant?.mcp_enabled ? 'success' : 'neutral'"
					/>
				</div>
				<p class="text-meta text-vecto-ink-secondary">
					{{
						__(
							"Connect Claude or any MCP client to this site. It works as you: it sees and changes only what your roles allow, and every write shows a preview first.",
						)
					}}
				</p>
				<p
					v-if="assistant && !assistant.mcp_enabled"
					role="note"
					class="rounded-4 bg-vecto-warning-tint px-2.5 py-2 text-meta text-vecto-warning-ink"
				>
					{{ __("An admin turns it on in System Settings → AI Agents → Enable MCP.") }}
				</p>
				<p
					v-if="assistant && !assistant.oauth_registration"
					role="note"
					class="rounded-4 bg-vecto-warning-tint px-2.5 py-2 text-meta text-vecto-warning-ink"
					data-part="vecto.assistant.oauth"
				>
					{{
						__(
							"To sign in from a client, an admin turns on OAuth Settings → Enable Dynamic Client Registration. Or connect with an API key and secret from your user's API Access.",
						)
					}}
				</p>
				<div class="flex flex-col gap-1">
					<span class="text-meta text-vecto-ink-muted">{{ __("Server Address") }}</span>
					<div class="flex items-center gap-1.5">
						<code
							class="min-w-0 flex-1 truncate rounded-2 bg-vecto-raised px-2 py-1 font-mono text-meta shadow-inset-line"
							>{{ url }}</code
						>
						<Button :label="__('Copy')" @click="copy(url, __('Address copied'))" />
					</div>
				</div>
				<ol class="flex list-decimal flex-col gap-1.5 pl-4 text-meta text-vecto-ink-secondary">
					<li>
						{{
							__(
								"Claude Desktop: Settings → Connectors → Add Custom Connector, paste the address, sign in.",
							)
						}}
					</li>
					<li>
						<span>{{ __("Claude Code: run this, then sign in when asked.") }}</span>
						<div class="mt-1 flex items-center gap-1.5">
							<code
								class="min-w-0 flex-1 truncate rounded-2 bg-vecto-raised px-2 py-1 font-mono text-label shadow-inset-line"
								>{{ command }}</code
							>
							<Button :label="__('Copy')" @click="copy(command, __('Command copied'))" />
						</div>
					</li>
					<li>{{ __("Ask it: “Find Vecto methods for loads.”") }}</li>
				</ol>
				<div class="flex items-center gap-2 text-label text-vecto-ink-muted">
					<span v-if="assistant" class="flex-1">
						{{
							__("{0} read tools · {1} write tools", [
								String(assistant.reads),
								String(assistant.writes),
							])
						}}
					</span>
					<a
						:href="GUIDE"
						target="_blank"
						rel="noopener"
						class="text-vecto-ink-secondary underline hover:text-vecto-ink"
						>{{ __("Full Setup Guide") }}</a
					>
				</div>
			</section>
		</div>
		<div class="shrink-0 border-t border-vecto-line px-3.5 py-2.5">
			<Textarea
				:rows="2"
				disabled
				:aria-label="__('Message Vecto AI')"
				:placeholder="__('Chat with Vecto AI is on the way')"
			/>
		</div>
	</aside>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { useRoute } from "vue-router"
import { Button, Textarea, toast } from "frappe-ui"
import ToneBadge from "@/components/ToneBadge.vue"
import IconButton from "@/components/IconButton.vue"
import VIcon from "@/components/VIcon.vue"
import VectoSparkle from "@/components/VectoSparkle.vue"
import { PANEL_WIDTH } from "@/layoutSync"
import { claudeCodeCommand, mcpUrl, pagePrompts, promptPage } from "@/assistant"
import { useSpace } from "@/stores/space"
import { recordTitle } from "@/recordTitle"
import { useSession } from "@/stores/session"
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
const session = useSession()
const space = useSpace()
const assistant = computed(() => session.boot?.assistant ?? null)
// A record page's prompts name the record: its ID from the address, its title from the breadcrumb (cleared on leaving).
const prompts = computed(() =>
	pagePrompts(
		promptPage(route?.name ? String(route.name) : null, route?.params ?? {}, space.space?.pages),
		route?.params ?? {},
		recordTitle.value?.title ?? null,
	),
)
const url = mcpUrl()
// Sign-in methods, API keys and troubleshooting (docs/CONNECT_AI_CLIENT.md).
const GUIDE = "https://github.com/Freight-Verse/vecto/blob/develop/docs/CONNECT_AI_CLIENT.md"
const command = claudeCodeCommand(url)

async function copy(text: string, done: string) {
	try {
		await navigator.clipboard.writeText(text)
		toast.success(done)
	} catch {
		toast.error(__("Couldn't copy: select the text and copy it yourself."))
	}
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
