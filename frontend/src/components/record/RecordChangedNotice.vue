<template>
	<!-- Changed by someone else while you edit (board 192, brief 0031): who, when and what; your edits stay until you
	     choose. See Changes shows theirs; Reload asks before discarding yours (board 192a). Any record page can use it. -->
	<div
		role="status"
		class="flex items-center gap-2.5 rounded-4 bg-vecto-info-tint px-3 py-2 text-vecto-info-ink"
	>
		<span class="size-1.5 shrink-0 rounded-full bg-vecto-info" aria-hidden="true" />
		<span class="min-w-0 flex-1">
			<b class="font-semibold">{{ __("Changed by {0}", [by]) }}</b>
			<template v-if="time">{{ " " + __("at {0}", [time]) }}</template><template v-if="summary"
				>: {{ summary }}</template
			>.
			{{
				edits === 1
					? __("Your unsaved edit is kept until you choose.")
					: __("Your {0} unsaved edits are kept until you choose.", [edits])
			}}
		</span>
		<Button
			variant="ghost"
			class="!text-vecto-info-ink"
			:label="__('See Changes')"
			@click="emit('see')"
		/>
		<Button :label="__('Reload')" @click="emit('reload')" />
	</div>
</template>

<script setup lang="ts">
import { Button } from "frappe-ui"

defineProps<{ by: string; time: string; summary: string; edits: number }>()
const emit = defineEmits<{ see: []; reload: [] }>()
</script>
