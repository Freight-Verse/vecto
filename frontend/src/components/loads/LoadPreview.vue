<template>
	<!-- Record Preview (canvas board 03): the clicked load at a glance, beside the list. -->
	<aside
		:aria-label="__('Preview of {0}', [row.load_number])"
		class="flex w-96 shrink-0 flex-col border-l border-vecto-line bg-vecto-raised text-shell"
		:class="overlay ? 'absolute inset-y-0 right-0 z-30 shadow-overlay' : 'relative'"
		@keydown.esc.stop="emit('close')"
	>
		<div class="flex h-10 shrink-0 items-center gap-1 border-b border-vecto-line pl-3.5 pr-2">
			<!-- The load itself is the title: its number and status, not a generic "Record Preview". -->
			<h2 class="flex min-w-0 flex-1 items-center gap-2">
				<span class="truncate font-semibold">{{ row.load_number }}</span>
				<StatusBadge :status="row.status" />
			</h2>
			<!-- Actions as icon buttons with tooltips, so the header stays one quiet row. -->
			<Button
				variant="ghost"
				icon="lucide-arrow-right-left"
				:aria-label="__('Change Status')"
				:tooltip="
					summary?.allowed_transitions.length ? __('Change Status') : __('No status change allowed')
				"
				:disabled="!summary?.allowed_transitions.length"
				:route="formRoute(true)"
			/>
			<!-- route makes these real links: ⌘-click or right-click opens the load in a new tab. -->
			<Button
				variant="ghost"
				icon="lucide-maximize-2"
				:aria-label="__('Open Load')"
				:tooltip="__('Open Load (Enter)')"
				:route="formRoute()"
			/>
			<Button
				variant="ghost"
				icon="lucide-x"
				:aria-label="__('Close Preview')"
				:tooltip="__('Close (Esc)')"
				@click="emit('close')"
			/>
		</div>
		<div class="flex min-h-0 flex-1 flex-col gap-3.5 overflow-auto p-3.5">
			<LoadGlance :load="row" :currency="currency" />

			<!-- What's missing (board 201): the load page's list, compact, with the count beside the heading. -->
			<section v-if="summary?.missing" aria-labelledby="pv-missing">
				<div class="mb-1 flex items-center gap-1.5">
					<h3 id="pv-missing" class="font-semibold">{{ missingTitle(summary.missing) }}</h3>
					<ToneBadge
						:label="summary.missing.count ? String(summary.missing.count) : __('None')"
						:tone="missingTone"
					/>
				</div>
				<MissingList compact :missing="summary.missing" @fix="goFix" />
			</section>

			<div>
				<div class="mb-1 font-semibold">{{ __("Activity") }}</div>
				<div v-if="loading" class="space-y-2" aria-busy="true">
					<div v-for="i in 3" :key="i" class="h-2.5 animate-pulse rounded-1 bg-vecto-line" />
				</div>
				<p v-else-if="!activity.length" class="text-vecto-ink-muted">
					{{ __("No status changes yet.") }}
				</p>
				<div v-for="a in activity" v-else :key="a.key" class="grid grid-cols-[70px_1fr] gap-2 py-1">
					<span class="text-label text-vecto-ink-muted">{{ a.time }}</span>
					<span>{{ a.text }}</span>
				</div>
			</div>
		</div>
	</aside>
</template>

<script setup lang="ts">
import { __ } from "@/translate"
import { computed, ref, watch } from "vue"
import { Button } from "frappe-ui"
import StatusBadge from "@/components/StatusBadge.vue"
import LoadGlance from "@/components/loads/LoadGlance.vue"
import MissingList from "@/components/loads/MissingList.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import { fixRoute, missingTitle, worst, type MissingItem } from "@/loadMissing"
import { useRouter } from "vue-router"
import { get } from "@/api"
import { timeAgo } from "@/notifications"
import type { LoadRow, LoadSummary } from "@/types"

const props = defineProps<{ row: LoadRow; currency: string | null; overlay: boolean }>()
const emit = defineEmits<{ close: [] }>()

function formRoute(changeStatus = false) {
	return {
		name: "load",
		params: { loadRef: props.row.load_number || props.row.name },
		...(changeStatus && { query: { action: "change-status" } }),
	}
}

const summary = ref<LoadSummary | null>(null)
const router = useRouter()
const missingTone = computed(() => worst(summary.value?.missing) ?? "success")

// A fix opens the load page on the tab that fixes it (?fix starts the action there), or the carrier.
function goFix(item: MissingItem) {
	router.push(fixRoute(item.fix, props.row.load_number || props.row.name))
}
const loading = ref(false)

const activity = computed(() =>
	(summary.value?.recent_status_log ?? []).map((l, i) => ({
		key: `${l.timestamp}-${i}`,
		time: timeAgo(l.timestamp),
		text: l.source
			? __("Status set to {0} ({1})", [l.status, __(l.source)])
			: __("Status set to {0}", [l.status]),
	})),
)

// Refetch when another load is shown, or when this one changed (moved on the Kanban, or saved by someone else: the
// list's row is refetched, brief 0031). The same load reads quietly: the preview stays while it does.
let ticket = 0 // only the latest request lands: an older one (before a Kanban move) never replaces a newer one
watch(
	() => [props.row.name, props.row.status, props.row.modified] as const,
	async ([name], before) => {
		const mine = ++ticket
		const same = before?.[0] === name && !!summary.value
		if (!same) {
			loading.value = true
			summary.value = null
		}
		try {
			const result = await get<LoadSummary>("vecto.api.load.get", { load: name })
			if (mine === ticket) summary.value = result
		} catch {
			if (mine === ticket && !same) summary.value = null
		} finally {
			if (mine === ticket) loading.value = false
		}
	},
	{ immediate: true },
)
</script>
