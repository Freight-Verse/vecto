<template>
	<!-- Log Check Call (brief 0042 part 1, board 24): where the truck is, a note and an optional ETA; previewed, then
	     confirmed. The ETA is typed in the stop's facility time, as stop windows are. -->
	<WritePreviewDialog
		v-model:open="open"
		method="vecto.api.tracking.log_check_call"
		:args="args"
		:title="__('Log Check Call on {0}', [load.load_number])"
		:subtitle="__('Check calls aren\'t changed after they\'re logged.')"
		:confirm-label="__('Log Check Call')"
		:disabled="!ready"
		:label="label"
		:show="show"
		@done="(r: WriteResult) => emit('done', r)"
	>
		<div class="grid grid-cols-2 gap-3">
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Type") }}</span>
				<Select v-model="eventType" :options="typeOptions" />
			</label>
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Source") }}</span>
				<Select v-model="source" :options="sourceOptions" />
			</label>
		</div>
		<label class="flex flex-col gap-1">
			<span :class="LBL">{{ __("Location") }}</span>
			<TextInput v-model="location" :placeholder="__('Meridian, MS')" />
		</label>
		<label class="flex flex-col gap-1">
			<span :class="LBL">{{ __("Note") }}</span>
			<Textarea v-model="notes" :rows="2" :placeholder="__('Moving 62 mph eastbound')" />
			<span :class="HELP">{{ __("Give a location, a note or both.") }}</span>
		</label>
		<div v-if="stopOptions.length && isCheckCall" class="grid grid-cols-2 gap-3">
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("ETA Stop") }}</span>
				<Select v-model="etaStop" :options="stopOptions" />
			</label>
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("ETA") }}</span>
				<DateTimePicker v-model="eta" :placeholder="__('No change')" />
				<span v-if="etaZone" :class="HELP">{{ __("Local time at the stop ({0})", [etaZone]) }}</span>
			</label>
		</div>
	</WritePreviewDialog>
</template>

<script setup lang="ts">
import { computed, ref } from "vue"
import { DateTimePicker, Select, Textarea, TextInput } from "frappe-ui"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { formatStamp } from "@/list/format"
import { etaStops, type Tracking } from "@/modules/tracking"
import { __ } from "@/translate"
import type { LoadSummary } from "@/types"
import type { WriteResult } from "@/writeFlow"

const props = defineProps<{ load: LoadSummary; tracking: Tracking }>()
const open = defineModel<boolean>("open", { required: true })
const emit = defineEmits<{ done: [result: WriteResult] }>()

const LBL = "text-meta text-vecto-ink-muted"
const HELP = "text-label text-vecto-ink-muted"
const FIELDS: Record<string, string> = {
	event_type: __("Type"),
	source: __("Source"),
	event_time: __("Time"),
	location_text: __("Location"),
	eta: __("ETA"),
	eta_stop: __("ETA Stop"),
	notes: __("Note"),
}

// The tracking as the dialog opened: a live refresh meanwhile doesn't move the choices.
const typeOptions = props.tracking.event_types.map((t) => ({ label: t.name, value: t.name }))
const sourceOptions = props.tracking.sources.map((s) => ({ label: __(s), value: s }))
const stopOptions = etaStops(props.tracking.stops)
const eventType = ref(
	props.tracking.event_types.find((t) => t.category === "Check Call")?.name ?? typeOptions[0]?.value ?? "",
)
const source = ref(props.tracking.sources[0] ?? "")
const location = ref("")
const notes = ref("")
const etaStop = ref(stopOptions[0]?.value ?? "")
const eta = ref("")
const etaZone = computed(() => props.tracking.stops.find((s) => s.name === etaStop.value)?.zone_abbr ?? null)

// Only a check call carries an ETA (the load's ETA is the latest check call's).
const isCheckCall = computed(
	() => props.tracking.event_types.find((t) => t.name === eventType.value)?.category === "Check Call",
)
const ready = computed(() => !!eventType.value && !!(location.value.trim() || notes.value.trim()))
const args = computed(() => ({
	load: props.load.name,
	values: {
		event_type: eventType.value,
		source: source.value,
		location: location.value.trim(),
		notes: notes.value.trim(),
		...(eta.value && isCheckCall.value ? { eta: eta.value, eta_stop: etaStop.value } : {}),
	},
}))

function label(field: string): string {
	return FIELDS[field] ?? field
}
function show(field: string, value: unknown): string {
	if (value == null || value === "") return "—"
	if (field === "event_time") return formatStamp(String(value))
	if (field === "source") return __(String(value))
	if (field === "eta" && etaZone.value) return `${String(value).slice(0, 16)} ${etaZone.value}`
	return String(value)
}
</script>
