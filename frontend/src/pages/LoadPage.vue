<template>
	<div class="mx-auto max-w-5xl p-6">
		<!-- Actions sit in the shell header (canvas board 11); the breadcrumb links back to Loads. -->
		<Teleport defer to="#page-actions">
			<template v-if="load">
				<Button :label="__('Open in Desk')" @click="openDesk" />
				<Button
					variant="solid"
					:label="__('Change Status')"
					:disabled="!load.allowed_transitions.length"
					@click="openDialog"
				/>
			</template>
		</Teleport>
		<ErrorState v-if="error" :error="error" class="mt-4" />
		<div v-else-if="!load" class="mt-4 space-y-3">
			<div class="h-8 w-48 animate-pulse rounded-1 bg-vecto-line" />
			<div class="h-32 animate-pulse rounded-4 bg-vecto-line" />
		</div>
		<template v-else>
			<div class="mt-2 flex flex-wrap items-center gap-3">
				<h1 class="font-mono text-2xl font-semibold">{{ load.load_number }}</h1>
				<StatusBadge :status="load.status" />
				<span class="text-sm text-vecto-ink-muted">{{ load.status_category }}</span>
			</div>

			<div class="mt-6 grid gap-4 md:grid-cols-3">
				<section class="rounded-4 border border-vecto-line bg-vecto-raised p-4 md:col-span-2">
					<h2 class="mb-3 text-sm font-medium text-vecto-ink-secondary">{{ __("Lane") }}</h2>
					<p class="text-lg">{{ load.origin_title }} → {{ load.destination_title }}</p>
					<dl class="mt-4 grid grid-cols-2 gap-x-6 gap-y-2 text-sm">
						<dt class="text-vecto-ink-muted">{{ __("Shipper") }}</dt>
						<dd>{{ load.shipper_title }}</dd>
						<dt class="text-vecto-ink-muted">{{ __("Carrier") }}</dt>
						<dd>{{ load.assigned_carrier_title || "—" }}</dd>
						<dt class="text-vecto-ink-muted">{{ __("Pickup") }}</dt>
						<dd>{{ load.pickup_date || "—" }}</dd>
						<dt class="text-vecto-ink-muted">{{ __("Delivery") }}</dt>
						<dd>{{ load.delivery_date || "—" }}</dd>
						<dt class="text-vecto-ink-muted">{{ __("PO Number") }}</dt>
						<dd>{{ load.po_number || "—" }}</dd>
						<dt class="text-vecto-ink-muted">{{ __("Type") }}</dt>
						<dd>{{ load.load_type || "—" }}</dd>
					</dl>
					<h2 class="mb-2 mt-6 text-sm font-medium text-vecto-ink-secondary">{{ __("Stops") }}</h2>
					<ol class="space-y-1 text-sm">
						<li v-for="stop in load.stops" :key="stop.sequence">
							{{ stop.sequence }}. {{ stop.stop_type }} ·
							{{ stop.scheduled_datetime || "unscheduled" }}
						</li>
					</ol>
				</section>
				<section class="space-y-4">
					<div class="rounded-4 border border-vecto-line bg-vecto-raised p-4 text-sm">
						<h2 class="mb-3 font-medium text-vecto-ink-secondary">{{ __("Totals") }}</h2>
						<dl class="grid grid-cols-2 gap-y-1">
							<dt class="text-vecto-ink-muted">{{ __("Sell") }}</dt>
							<dd class="text-right">{{ money(load.total_sell) }}</dd>
							<dt class="text-vecto-ink-muted">{{ __("Buy") }}</dt>
							<dd class="text-right">{{ money(load.total_buy) }}</dd>
							<dt class="font-medium">{{ __("Margin") }}</dt>
							<dd class="text-right font-medium">{{ money(load.margin) }}</dd>
						</dl>
					</div>
					<div class="rounded-4 border border-vecto-line bg-vecto-raised p-4 text-sm">
						<h2 class="mb-3 font-medium text-vecto-ink-secondary">
							{{ __("Recent Status Changes") }}
						</h2>
						<ul class="space-y-2">
							<li v-for="row in load.recent_status_log" :key="row.timestamp + row.status">
								<StatusBadge :status="row.status" />
								<span class="ml-2 text-xs text-vecto-ink-muted"
									>{{ row.timestamp.slice(0, 16) }} · {{ __(row.source || "User") }}</span
								>
							</li>
						</ul>
					</div>
				</section>
			</div>
		</template>

		<Dialog v-model="dialogOpen" :options="{ title: __('Change Status') }">
			<template #default>
				<div v-if="flow.state.step === 'choose'" class="space-y-3">
					<label class="block text-sm">
						{{ __("New Status") }}
						<select
							v-model="toStatus"
							class="mt-1 w-full rounded-3 border border-vecto-line bg-vecto-raised px-2 py-1.5"
						>
							<option v-for="t in load?.allowed_transitions" :key="t.status" :value="t.status">
								{{ t.status }} ({{ t.category }})
							</option>
						</select>
					</label>
					<label v-if="needsReason" class="block text-sm">
						{{ __("Reason") }}
						<textarea
							v-model="reason"
							rows="3"
							class="mt-1 w-full rounded-3 border border-vecto-line bg-vecto-raised px-2 py-1.5"
						/>
					</label>
				</div>
				<div
					v-else-if="flow.state.step === 'preview' && flow.state.preview"
					class="space-y-2 text-sm"
				>
					<p>
						Move <b class="font-mono">{{ load?.load_number }}</b> from
						<b>{{ flow.state.preview.from_status }}</b> ({{ flow.state.preview.from_category }})
						to <b>{{ flow.state.preview.to_status }}</b> ({{ flow.state.preview.to_category }})?
					</p>
					<ul class="rounded-3 bg-vecto-surface p-2 text-xs">
						<li v-for="(c, i) in flow.state.preview.preview?.changes" :key="i">
							{{ c.field }}: {{ c.from }} → {{ c.to }}
						</li>
					</ul>
				</div>
				<p v-else-if="flow.state.step === 'done'" class="text-sm">
					Status changed to <b>{{ flow.state.result?.to_status }}</b>.
				</p>
				<ErrorState v-if="flow.state.error" :error="flow.state.error" class="mt-3" />
			</template>
			<template #actions>
				<div class="flex justify-end gap-2">
					<Button
						v-if="flow.state.step !== 'done'"
						:label="__('Cancel')"
						@click="dialogOpen = false"
					/>
					<Button
						v-if="flow.state.step === 'choose'"
						variant="solid"
						:label="__('Preview')"
						:loading="flow.state.busy"
						:disabled="!toStatus || (needsReason && !reason.trim())"
						@click="flow.runPreview(toStatus, reason || undefined)"
					/>
					<Button
						v-if="flow.state.step === 'preview'"
						variant="solid"
						:label="__('Confirm')"
						:loading="flow.state.busy"
						@click="flow.confirm(toStatus, reason || undefined)"
					/>
					<Button
						v-if="flow.state.step === 'done'"
						variant="solid"
						:label="__('Close')"
						@click="closeDone"
					/>
				</div>
			</template>
		</Dialog>
	</div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { useRoute, useRouter } from "vue-router"
import { Button, Dialog } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import StatusBadge from "@/components/StatusBadge.vue"
import { ApiError, get } from "@/api"
import { createStatusChange } from "@/statusChange"
import type { LoadSummary } from "@/types"

const props = defineProps<{ loadRef: string }>()
const load = ref<LoadSummary | null>(null)
const error = ref<ApiError | null>(null)
const dialogOpen = ref(false)
const toStatus = ref("")
const reason = ref("")
const flow = ref(createStatusChange(props.loadRef))

const needsReason = computed(
	() => !!load.value?.allowed_transitions.find((t) => t.status === toStatus.value)?.requires_reason,
)

const route = useRoute()
const router = useRouter()

async function fetchLoad() {
	error.value = null
	try {
		load.value = await get<LoadSummary>("vecto.api.load.get", { load: props.loadRef })
		// Record Preview's Change Status lands here with ?action=change-status: open the dialog once.
		if (route.query.action === "change-status" && load.value.allowed_transitions.length) {
			router.replace({ query: {} })
			openDialog()
		}
	} catch (e) {
		error.value = e as ApiError
	}
}

function openDialog() {
	flow.value = createStatusChange(load.value?.name || props.loadRef)
	toStatus.value = load.value?.allowed_transitions[0]?.status || ""
	reason.value = ""
	dialogOpen.value = true
}

function closeDone() {
	dialogOpen.value = false
	fetchLoad()
}

function openDesk() {
	if (load.value) window.location.href = `/app/load-order/${load.value.name}`
}

function money(value: number) {
	const currency = load.value?.currency || undefined
	return new Intl.NumberFormat(undefined, { style: currency ? "currency" : "decimal", currency }).format(
		value || 0,
	)
}

watch(() => props.loadRef, fetchLoad, { immediate: true })
</script>
