<template>
	<!-- Tracking (brief 0042 part 1, board 24): the load's progress through its stops with the ETA, then its check
	     calls. The map (Live Location) waits for a map provider. -->
	<div v-if="error && !data" class="flex flex-col gap-3">
		<ErrorState :error="error" />
		<div><Button :label="__('Try Again')" @click="fetchTracking()" /></div>
	</div>
	<div v-else-if="!data" class="flex flex-col gap-3" aria-busy="true">
		<div class="h-28 animate-pulse rounded-4 border border-vecto-line bg-vecto-surface" />
		<div class="h-48 animate-pulse rounded-4 border border-vecto-line bg-vecto-surface" />
	</div>
	<template v-else>
		<section
			class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised text-shell"
			aria-labelledby="tracking-progress"
			data-part="vecto.load.tracking.progress"
		>
			<div class="flex flex-wrap items-center gap-2 px-3.5 py-2.5">
				<h2 id="tracking-progress" class="flex-1 font-semibold">{{ __("Progress") }}</h2>
				<ToneBadge v-if="data.eta" :label="etaText(data.eta)" :tone="etaTone" />
			</div>
			<ol v-if="data.stops.length" class="flex gap-0 px-3.5 pb-3.5">
				<li
					v-for="(s, i) in data.stops"
					:key="s.name"
					class="min-w-0 flex-1"
					:aria-current="s.state === 'next' || s.state === 'here' ? 'step' : undefined"
				>
					<div class="flex items-center">
						<span
							class="size-3 shrink-0 rounded-full border-2"
							:class="DOT[s.state]"
							aria-hidden="true"
						/>
						<span
							v-if="i < data.stops.length - 1"
							class="mx-1 h-0.5 flex-1"
							:class="
								s.state === 'done'
									? 'bg-vecto-success'
									: 'border-t-2 border-dashed border-vecto-line-strong'
							"
							aria-hidden="true"
						/>
					</div>
					<div class="mt-1.5 pr-3">
						<div class="font-medium">
							{{ __(s.stop_type) }}
							<span class="sr-only">· {{ STATE[s.state] }}</span>
						</div>
						<div class="truncate text-meta text-vecto-ink-muted" :title="s.place || ''">
							{{ s.place || "—" }} · {{ stopTime(s) }}
						</div>
					</div>
				</li>
			</ol>
			<p v-else class="px-3.5 pb-3.5 text-meta text-vecto-ink-muted">
				{{ __("This load has no stops.") }}
			</p>
		</section>

		<section
			class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised text-shell"
			aria-labelledby="tracking-calls"
			data-part="vecto.load.tracking.check_calls"
		>
			<div class="flex flex-wrap items-center gap-2 px-3.5 py-2.5">
				<h2 id="tracking-calls" class="flex-1 font-semibold">{{ __("Check Calls") }}</h2>
				<span
					v-if="dueText"
					class="text-meta"
					:class="overdue ? 'text-vecto-danger-ink' : 'text-vecto-ink-muted'"
				>
					{{ dueText }}
				</span>
				<Button
					v-if="data.can_log"
					variant="solid"
					:label="__('Log Check Call')"
					@click="logOpen = true"
				/>
			</div>
			<div v-if="!data.events.length" class="border-t border-vecto-line px-3.5 py-6 text-center">
				<div class="font-semibold">{{ __("No check calls yet") }}</div>
				<div class="mt-0.5 text-meta text-vecto-ink-muted">
					{{
						data.can_log
							? __("Log where the truck is and when it will arrive with Log Check Call.")
							: __("Check calls are logged from dispatch to delivery.")
					}}
				</div>
			</div>
			<table v-else class="w-full table-fixed border-separate border-spacing-0">
				<thead>
					<tr>
						<th scope="col" :class="[TH, 'w-[14%]']">{{ __("Time") }}</th>
						<th scope="col" :class="[TH, 'w-[18%]']">{{ __("Source") }}</th>
						<th scope="col" :class="[TH, 'w-[22%]']">{{ __("Location") }}</th>
						<th scope="col" :class="TH">{{ __("Note") }}</th>
					</tr>
				</thead>
				<tbody>
					<tr v-for="e in data.events" :key="e.name" :data-event="e.name">
						<td :class="[TD, 'font-mono text-meta tabular-nums']" :title="formatStamp(e.at)">
							{{ formatShortTime(e.at) }}
						</td>
						<td :class="TD">
							{{ __(e.source) }}
							<span
								v-if="e.category !== 'Check Call'"
								class="block text-meta text-vecto-ink-muted"
							>
								{{ e.event_type }}
							</span>
						</td>
						<td :class="[TD, 'truncate']" :title="e.location || ''">{{ e.location || "—" }}</td>
						<td :class="TD">
							<span>{{ e.notes || "—" }}</span>
							<span v-if="e.eta" class="block text-meta text-vecto-ink-muted">
								{{ __("ETA {0}", [formatWindow(e.eta, null, e.eta_zone_abbr)]) }}
							</span>
							<span class="block text-label text-vecto-ink-muted">{{ e.by }}</span>
						</td>
					</tr>
				</tbody>
			</table>
		</section>

		<LogCheckCallDialog
			v-if="logOpen"
			v-model:open="logOpen"
			:load="load"
			:tracking="data"
			@done="onLogged"
		/>
	</template>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { parseServerTime } from "@/siteTime"
import { Button } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import LogCheckCallDialog from "@/components/loads/LogCheckCallDialog.vue"
import { ApiError, get } from "@/api"
import { formatShortTime, formatStamp, formatWindow } from "@/list/format"
import { etaText, nextDueText, stopTime, type Tracking, type TrackingStop } from "@/modules/tracking"
import { useLive } from "@/realtime"
import { __ } from "@/translate"
import type { LoadSummary } from "@/types"
import type { WriteResult } from "@/writeFlow"

const props = defineProps<{ load: LoadSummary }>()

const TH =
	"h-8 border-b border-t border-vecto-line bg-vecto-surface px-2 py-0 text-left text-meta font-medium text-vecto-ink-muted first:pl-3.5 last:pr-3.5"
const TD =
	"border-b border-vecto-line px-2 py-1.75 align-top first:pl-3.5 last:pr-3.5 [tr:last-child>&]:border-b-0"
const DOT: Record<TrackingStop["state"], string> = {
	done: "border-vecto-success bg-vecto-success",
	here: "border-vecto-info bg-vecto-info",
	next: "border-vecto-info bg-vecto-raised",
	later: "border-vecto-line-strong bg-vecto-raised",
}
const STATE: Record<TrackingStop["state"], string> = {
	done: __("done"),
	here: __("arrived"),
	next: __("next"),
	later: __("later"),
}

const data = ref<Tracking | null>(null)
const error = ref<ApiError | null>(null)
const logOpen = ref(false)
const now = ref(new Date())
let ticket = 0

// One read at a time: an answer for an older request, or for another load, is dropped.
async function fetchTracking() {
	const mine = ++ticket
	const load = props.load.name
	try {
		const fresh = await get<Tracking>("vecto.api.tracking.get", { load })
		if (mine !== ticket || load !== props.load.name) return
		data.value = fresh
		error.value = null
		now.value = new Date()
	} catch (e) {
		if (mine !== ticket || load !== props.load.name) return
		error.value = e instanceof ApiError ? e : new ApiError([{ code: "ERROR", message: String(e) }])
	}
}

watch(
	() => props.load.name,
	() => {
		data.value = null
		error.value = null
		logOpen.value = false
		fetchTracking()
	},
	{ immediate: true },
)
// The load changed (a stop's actual time, its status): progress and "next due" follow.
watch(
	() => props.load.modified,
	() => fetchTracking(),
)
// A check call logged by someone else shows; the dialog being open holds the refresh.
useLive(
	() => fetchTracking(),
	() => ({ doctypes: ["Load Event"], busy: () => logOpen.value }),
)

// The clock moves on its own, so "Next due" turns into "Overdue" without a new read.
let clock: ReturnType<typeof setInterval> | undefined
onMounted(() => {
	clock = setInterval(() => (now.value = new Date()), 30_000)
})
onBeforeUnmount(() => clearInterval(clock))

const dueText = computed(() => (data.value ? nextDueText(data.value, now.value) : ""))
const overdue = computed(
	() =>
		!!data.value?.next_due &&
		(parseServerTime(data.value.next_due)?.getTime() ?? NaN) <= now.value.getTime(),
)
const etaTone = computed(() => {
	const late = data.value?.eta?.minutes_late
	return late != null && late > 0 ? "warning" : "info"
})

function onLogged(result: WriteResult) {
	const fresh = result.tracking as Tracking | undefined
	if (fresh && fresh.load === props.load.name) {
		++ticket // newer than any read in flight
		data.value = fresh
		now.value = new Date()
	} else fetchTracking()
}
</script>
