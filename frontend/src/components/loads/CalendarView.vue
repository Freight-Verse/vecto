<template>
	<!-- Calendar view (canvas board 14): pickup and delivery appointments from the loads matching the list's search and
	     filters, on Frappe UI's Calendar (frappe-ui/experimental). Times are in the site time zone (brief 0015);
	     facility time zones come with #144. Solid outline: appointment Confirmed; dashed: not yet. -->
	<div class="flex min-h-0 min-w-0 flex-1 flex-col bg-vecto-raised">
		<div
			v-if="error"
			role="alert"
			class="m-6 flex items-center gap-3 rounded-4 bg-vecto-danger-tint px-4 py-3.5 text-vecto-danger-ink"
		>
			<span class="flex-1"
				><b>{{ __("Couldn't load the calendar.") }}</b> {{ error.errors[0]?.message }}</span
			>
			<Button :label="__('Retry')" @click="load()" />
		</div>
		<div class="min-h-0 flex-1">
			<Calendar
				:events="events"
				:loading="loading"
				:config="CONFIG"
				:on-click="openEvent"
				:on-dbl-click="openEvent"
				:on-cell-click="() => {}"
				@range-change="onRange"
			>
				<template
					#header="{
						currentMonthYear,
						enabledModes,
						activeView,
						decrement,
						increment,
						updateActiveView,
						setCalendarDate,
					}"
				>
					<div
						class="flex h-9 shrink-0 items-center gap-2 border-b border-vecto-line bg-vecto-surface px-3 text-meta text-vecto-ink-secondary"
					>
						<TabButtons
							:model-value="activeView"
							:options="modeOptions(enabledModes)"
							:aria-label="__('Calendar Mode')"
							@update:model-value="(m) => setMode(updateActiveView, m)"
						/>
						<Button
							variant="ghost"
							icon="lucide-chevron-left"
							:aria-label="__('Previous')"
							@click="decrement"
						/>
						<Button variant="ghost" :label="__('Today')" @click="setCalendarDate()" />
						<Button
							variant="ghost"
							icon="lucide-chevron-right"
							:aria-label="__('Next')"
							@click="increment"
						/>
						<span class="text-shell font-semibold text-vecto-ink">{{ currentMonthYear }}</span>
						<span>{{ shownNote }}</span>
						<span class="flex-1" />
						<label class="flex items-center gap-1.5">
							{{ __("Date Field") }}
							<Select v-model="dateField" :options="DATE_FIELDS" class="w-44" />
						</label>
						<span class="flex items-center gap-1">
							<span
								class="size-2 rounded-marker border border-vecto-info bg-vecto-info-tint"
								aria-hidden="true"
							/>
							{{ __("Pickup") }}
						</span>
						<span class="flex items-center gap-1">
							<span
								class="size-2 rounded-marker border border-vecto-success bg-vecto-success-tint"
								aria-hidden="true"
							/>
							{{ __("Delivery") }}
						</span>
					</div>
				</template>
			</Calendar>
		</div>
	</div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { Button, Select, TabButtons } from "frappe-ui"
import { Calendar, type CalendarConfig, type CalendarMode } from "frappe-ui/experimental"
import { ApiError, get } from "@/api"
import { toCalendarEvents, type StopEvent } from "@/loadCalendar"
import { __ } from "@/translate"

const props = defineProps<{ searchArgs: Record<string, unknown> }>()
const emit = defineEmits<{ "open-load": [loadNumber: string] }>()

// Read-only: no new or edited events here; changes go through the Load Form (brief 0015).
const CONFIG: Partial<CalendarConfig> = {
	disableModes: ["Agenda"],
	defaultMode: "Week",
	isEditMode: false,
	hourHeight: 52, // canvas board 14
	scrollToHour: 6,
	timeFormat: "24h",
	enableShortcuts: false, // R and F belong to the list toolbar
	weekends: [],
}
const DATE_FIELDS = [
	{ label: __("Pickup and Delivery"), value: "both" },
	{ label: __("Pickup Date"), value: "pickup" },
	{ label: __("Delivery Date"), value: "delivery" },
]

// Mode buttons: Frappe UI TabButtons over the calendar's own enabled modes, labels translated.
function modeOptions(modes: { value: CalendarMode }[]) {
	return modes.map((m) => ({ label: __(m.value), value: m.value }))
}
function setMode(update: (mode: CalendarMode) => void, mode: string | number) {
	update(mode as CalendarMode)
}

const dateField = ref("both")
const range = ref<{ startDate: string; endDate: string } | null>(null)
const raw = ref<StopEvent[]>([])
const truncated = ref(false)
const loading = ref(false)
const error = ref<ApiError | null>(null)

const events = computed(() => toCalendarEvents(raw.value))
const shownNote = computed(() =>
	truncated.value
		? __("Showing the first 500 loads. Narrow the filters to see the rest.")
		: __("{0} appointments", [raw.value.length]),
)

let run = 0
// quiet: a change elsewhere (brief 0031); the events stay on screen, and a failure leaves them as they were.
async function load(quiet = false) {
	if (!range.value) return
	const mine = ++run
	if (!quiet) {
		loading.value = true
		error.value = null
	}
	try {
		const out = await get<{ events: StopEvent[]; truncated: boolean }>("vecto.api.load.stop_events", {
			...props.searchArgs,
			start: range.value.startDate,
			end: range.value.endDate,
			date_field: dateField.value,
		})
		if (mine !== run) return
		raw.value = out.events
		truncated.value = out.truncated
	} catch (e) {
		if (mine === run && !quiet)
			error.value =
				e instanceof ApiError ? e : new ApiError([{ code: "LOAD_FAILED", message: String(e) }])
	} finally {
		if (mine === run) loading.value = false
	}
}

function onRange(payload: { startDate: string; endDate: string }) {
	range.value = { startDate: payload.startDate, endDate: payload.endDate }
	load()
}

function openEvent({ calendarEvent }: { calendarEvent: Record<string, unknown> }) {
	const number = String(calendarEvent.loadNumber || calendarEvent.title || "")
	if (number) emit("open-load", number)
}

watch(
	() => JSON.stringify(props.searchArgs) + dateField.value,
	() => load(),
)
defineExpose({ reload: load })
</script>
