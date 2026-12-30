<template>
	<!-- Vecto AI isn't on for this person (boards 177, 178). A TMS Admin is sent to Settings → Vecto AI; others see
	who can turn it on. Connecting a model from here and asking a TMS Admin come in a later brief. -->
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
							"Pick the Chat Model and turn on Chat Sends Data to the Provider. Models and their keys are set up in Frappe's Settings → Models.",
						)
					}}
				</p>
				<div class="flex flex-wrap justify-center gap-2 pt-2">
					<Button
						variant="solid"
						:label="__('Open Settings')"
						data-part="vecto.chat.not-set-up.settings"
						@click="emit('settings')"
					/>
					<Button :label="__('Open Models')" href="/app/flow-model" />
				</div>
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
import { Button } from "frappe-ui"
import AiMark from "./AiMark.vue"
import { __ } from "@/translate"

defineProps<{ reason: string; canManage: boolean }>()
const emit = defineEmits<{ settings: [] }>()
// Connecting an MCP client works without chat (docs/CONNECT_AI_CLIENT.md).
const GUIDE = "https://github.com/Freight-Verse/vecto/blob/develop/docs/CONNECT_AI_CLIENT.md"
</script>
