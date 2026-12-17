<template>
	<Dialog v-model="open" :options="{ title: __('Keyboard Shortcuts') }">
		<template #default>
			<dl class="grid grid-cols-[auto_1fr] items-center gap-x-4 gap-y-2 text-sm">
				<template v-for="s in SHORTCUTS" :key="s.keys">
					<dt>
						<kbd
							class="rounded-1 border border-b-2 border-vecto-line bg-vecto-surface px-1.5 font-mono text-xs"
						>
							{{ s.keys }}
						</kbd>
					</dt>
					<dd>{{ s.label }}</dd>
				</template>
			</dl>
		</template>
	</Dialog>
</template>

<script setup lang="ts">
import { Dialog } from "frappe-ui"
import { SHORTCUTS } from "@/shortcuts"

const open = defineModel<boolean>({ required: true })
</script>
