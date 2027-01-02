<template>
	<!-- Who Can See It (board 185): Only Me, or the roles the person may share with. Picking a role shares it; taking
	     off the last one makes it private again. -->
	<div class="flex flex-col gap-1" data-part="vecto.reports.ai.who">
		<div class="flex flex-wrap gap-1.5" role="group" :aria-label="__('Who Can See It')">
			<button
				v-for="chip in chips"
				:key="chip.value"
				type="button"
				:aria-pressed="chip.on"
				class="h-7 rounded-full border px-2.5 text-meta focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal max-lg:min-h-10"
				:class="
					chip.on
						? 'border-vecto-line-strong bg-vecto-hover font-medium text-vecto-ink'
						: 'border-vecto-line text-vecto-ink-secondary hover:bg-vecto-hover'
				"
				@click="pick(chip.value)"
			>
				{{ chip.label }}
			</button>
		</div>
		<p class="text-label text-vecto-ink-muted">
			{{ __("Each person sees only the records they can read.") }}
		</p>
	</div>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { __ } from "@/translate"

const props = defineProps<{ roles: string[] }>() // the roles the person may share with
const onlyMe = defineModel<boolean>("onlyMe", { required: true })
const picked = defineModel<string[]>("picked", { required: true })

const ONLY_ME = "__only_me__"
// A role the report is already shared with stays listed, so its owner can take it off.
const choices = computed(() => [...new Set([...props.roles, ...picked.value])])
const chips = computed(() => [
	{ value: ONLY_ME, label: __("Only Me"), on: onlyMe.value },
	...choices.value.map((r) => ({ value: r, label: __(r), on: !onlyMe.value && picked.value.includes(r) })),
])

function pick(value: string) {
	if (value === ONLY_ME) {
		onlyMe.value = true
		picked.value = []
		return
	}
	const next = picked.value.includes(value)
		? picked.value.filter((r) => r !== value)
		: [...picked.value, value]
	picked.value = next
	onlyMe.value = next.length === 0
}
</script>
