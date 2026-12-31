<template>
	<!-- Today's company AI tokens are used up (brief 0050 part 3, board 128): a banner above the composer. Use My
	     Models switches to the person's own key, which still answers; Ask for More tells the TMS Admins, after a
	     preview. Everything else in Vecto still works by hand. -->
	<div
		role="status"
		class="mb-2 rounded-4 border border-vecto-warning bg-vecto-warning-tint px-3 py-2 text-meta text-vecto-warning-ink"
		data-part="vecto.chat.limit"
	>
		<p>
			{{
				__(
					"You've used today's company AI tokens. They reset at midnight. Everything still works by hand.",
				)
			}}
		</p>
		<div class="mt-1.5 flex flex-wrap gap-2">
			<Button
				v-if="ownModel"
				size="sm"
				:label="__('Use My Models')"
				data-part="vecto.chat.limit.own"
				@click="chat.model = ownModel"
			/>
			<Button
				size="sm"
				:label="asked ? __('Asked') : __('Ask for More')"
				:disabled="asked"
				data-part="vecto.chat.limit.ask"
				@click="asking = true"
			/>
		</div>
		<WritePreviewDialog
			v-if="asking"
			v-model:open="asking"
			method="vecto.api.ai_usage.ask_for_more"
			:args="{}"
			:title="__('Ask for More AI Tokens')"
			:confirm-label="__('Ask')"
			:label="(f: string) => f"
			:show="(_f: string, v: unknown) => String(v ?? '')"
			@done="onAsked"
			@previewed="onSettled"
			@settled="onSettled"
		>
			<!-- Nothing changes on a record: the preview is who gets told, and what. -->
			<template #preview="{ result }">
				<ul class="space-y-1 text-shell" data-part="vecto.chat.limit.ask.preview">
					<li v-for="(n, i) in result?.preview?.notifications ?? []" :key="i">{{ n }}</li>
				</ul>
			</template>
		</WritePreviewDialog>
	</div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue"
import { Button, toast } from "frappe-ui"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { ApiError } from "@/api"
import { useChat } from "@/stores/chat"
import { __ } from "@/translate"

const chat = useChat()
const asking = ref(false)
const asked = ref(false)
// Only when the person may pick a model: with choosing off, their role's default is what answers.
const ownModel = computed(() => (chat.status?.choose === false ? null : chat.firstOwnModel))

// Read the counts again every minute while the banner shows: midnight, or a TMS Admin raising the limit, clears it
// without reopening the chat (sending is held, so no answer refreshes them).
const RECHECK_MS = 60_000
let timer: ReturnType<typeof setInterval> | null = null
onMounted(() => (timer = setInterval(() => void chat.loadStatus(true), RECHECK_MS)))
onUnmounted(() => timer && clearInterval(timer))

function onAsked() {
	asked.value = true
	toast.success(__("The TMS Admins have your request."))
}

function onSettled(error: Error | null) {
	// Asked already today (said by the preview, or by Confirm): nothing new to send, and the button says so.
	if (error instanceof ApiError && error.errors.some((e) => e.code === "NO_CHANGE")) {
		asked.value = true
		asking.value = false
		toast.success(__("You already asked today. A TMS Admin has it."))
	}
}
</script>
