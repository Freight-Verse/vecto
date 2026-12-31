<template>
	<!-- Vecto AI isn't on for this person (boards 177, 178, 179). A TMS Admin connects a provider here (brief 0050)
	or opens Settings; others see who can turn it on. -->
	<div class="min-h-0 flex-1 overflow-auto px-3.5 py-6" data-part="vecto.chat.not-set-up">
		<div class="flex flex-col items-center gap-2 text-center">
			<AiMark :size="84" />
			<h2 class="pt-2 text-lg font-semibold">
				{{ canManage ? __("Set Up Vecto AI") : __("Vecto AI Isn't On Yet") }}
			</h2>
			<p class="text-vecto-ink-secondary">{{ reason }}</p>
			<template v-if="canManage">
				<p class="text-meta text-vecto-ink-muted">
					{{
						__(
							"Connect a provider and add its key, then turn on Chat Sends Data to the Provider in Vecto Settings.",
						)
					}}
				</p>
				<div class="grid w-full grid-cols-2 gap-2 pt-2" data-part="vecto.chat.not-set-up.connect">
					<button
						v-for="k in KINDS"
						:key="k.kind"
						type="button"
						class="flex flex-col items-start gap-0.5 rounded-4 border border-vecto-line bg-vecto-raised px-3 py-2.5 text-left hover:bg-vecto-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
						@click="connecting = k.kind"
					>
						<span class="font-medium">{{ k.label }}</span>
						<span class="text-label text-vecto-ink-muted">{{ k.hint }}</span>
					</button>
				</div>
				<p class="text-label text-vecto-ink-muted">
					{{ __("Keys are hidden after saving. Manage them in Settings · AI Models.") }}
				</p>
				<div class="flex flex-wrap justify-center gap-2 pt-1">
					<Button
						variant="solid"
						:label="__('Open Settings')"
						data-part="vecto.chat.not-set-up.settings"
						@click="emit('settings')"
					/>
				</div>
				<ConnectProviderDialog
					v-if="connecting"
					:key="connecting"
					:open="!!connecting"
					:kind="connecting"
					@update:open="(v: boolean) => !v && (connecting = null)"
					@done="onConnected"
				/>
			</template>
			<p v-else class="text-meta text-vecto-ink-muted">
				{{ __("A TMS Admin turns it on in Settings → Vecto AI.") }}
			</p>
			<a
				:href="GUIDE"
				target="_blank"
				rel="noopener"
				class="pt-4 text-meta text-vecto-ink-secondary underline hover:text-vecto-ink"
				data-part="vecto.chat.not-set-up.mcp"
				>{{ __("Meanwhile, use Vecto from Claude or another AI client") }}</a
			>
		</div>
	</div>
</template>

<script setup lang="ts">
import { ref } from "vue"
import { Button, toast } from "frappe-ui"
import AiMark from "./AiMark.vue"
import ConnectProviderDialog from "@/components/settings/ConnectProviderDialog.vue"
import { KINDS, type ProviderKind } from "@/modules/aiModels"
import { useChat } from "@/stores/chat"
import { __ } from "@/translate"

defineProps<{ reason: string; canManage: boolean }>()
const emit = defineEmits<{ settings: [] }>()
// Connecting an MCP client works without chat (docs/CONNECT_AI_CLIENT.md).
const GUIDE = "https://github.com/Freight-Verse/vecto/blob/develop/docs/CONNECT_AI_CLIENT.md"
const connecting = ref<ProviderKind | null>(null)

function onConnected() {
	connecting.value = null
	toast.success(__("Provider connected"))
	void useChat().loadStatus(true)
}
</script>
