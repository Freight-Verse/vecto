<template>
	<!-- Load Summary block (brief 0024): the load picked in another block, or a fixed one, built from the Record
	     Preview's parts (canvas board 03). -->
	<div class="flex min-w-0 flex-col rounded-4 border border-vecto-line bg-vecto-raised text-shell">
		<EmptyState v-if="!record" :title="__('No Load Selected')" :text="hint" />
		<div v-else-if="error" class="flex flex-col items-start gap-2 p-3.5">
			<ErrorState :error="error" class="self-stretch" />
			<Button :label="__('Retry')" @click="refresh" />
		</div>
		<div v-else-if="!load" class="flex flex-col gap-3 p-3.5" aria-busy="true">
			<div class="h-4 w-40 animate-pulse rounded-1 bg-vecto-line motion-reduce:animate-none" />
			<div class="h-24 animate-pulse rounded-4 bg-vecto-line motion-reduce:animate-none" />
			<div class="h-20 animate-pulse rounded-1 bg-vecto-line motion-reduce:animate-none" />
		</div>
		<template v-else>
			<div class="flex h-10 shrink-0 items-center gap-1 border-b border-vecto-line pl-3.5 pr-2">
				<h2 class="flex min-w-0 flex-1 items-center gap-2">
					<span class="truncate font-semibold">{{ load.load_number }}</span>
					<StatusBadge :status="load.status" />
				</h2>
				<Button
					variant="ghost"
					icon="lucide-refresh-cw"
					:aria-label="__('Refresh')"
					:tooltip="__('Refresh')"
					:loading="loading"
					@click="refresh"
				/>
				<Button
					variant="ghost"
					icon="lucide-maximize-2"
					:aria-label="__('Open Load')"
					:tooltip="__('Open Load')"
					:route="{ name: 'load', params: { loadRef: load.load_number || load.name } }"
				/>
			</div>
			<div class="flex flex-col gap-3.5 p-3.5">
				<LoadGlance :load="load" :currency="session.boot?.currency ?? null" />
			</div>
		</template>
	</div>
</template>

<script setup lang="ts">
import { computed, watch } from "vue"
import { Button } from "frappe-ui"
import EmptyState from "@/components/EmptyState.vue"
import ErrorState from "@/components/ErrorState.vue"
import StatusBadge from "@/components/StatusBadge.vue"
import LoadGlance from "@/components/loads/LoadGlance.vue"
import type { ContextProps } from "@/registry/context"
import { useBlockData } from "@/registry/data"
import { useSession } from "@/stores/session"
import { __ } from "@/translate"
import type { LoadSummary } from "@/types"

const props = defineProps<ContextProps>()
const session = useSession()

const {
	data: load,
	error,
	loading,
	refresh,
} = useBlockData<LoadSummary>(
	"vecto.api.load.get",
	() => (props.record ? { load: props.record.name } : null),
	{ doctypes: ["Load Order"] },
)

// The source re-read the same load (a refresh, a Kanban move): read it again here too.
watch(
	() => props.record,
	(now, before) => now && now.name === before?.name && refresh(),
)

const hint = computed(() =>
	props.contextSource
		? __("Pick a load in {0} to see it here.", [props.contextSource])
		: __("Pick a load to see it here."),
)
</script>
