<template>
	<!-- A widget's card (canvas `.card` with `.sec-h`): title, an optional note, and the block's own error with Retry.
	     The component shows its loading and empty states in the slot. -->
	<section
		:aria-labelledby="titleId"
		class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised text-shell"
	>
		<div class="flex items-center gap-2 px-3.5 py-2.5">
			<h2 :id="titleId" class="flex-1 font-semibold">{{ title }}</h2>
			<span v-if="note" class="text-label text-vecto-ink-muted">{{ note }}</span>
		</div>
		<div v-if="error" class="flex flex-col items-start gap-2 px-3.5 pb-3">
			<ErrorState :error="error" class="self-stretch" />
			<Button :label="__('Retry')" @click="emit('retry')" />
		</div>
		<slot v-else />
	</section>
</template>

<script setup lang="ts">
import { useId } from "vue"
import { Button } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import type { ApiError } from "@/api"

defineProps<{ title: string; note?: string | null; error?: ApiError | null }>()
const emit = defineEmits<{ retry: [] }>()
const titleId = useId()
</script>
