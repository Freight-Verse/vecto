<template>
	<!-- Save as Report (brief 0052, board 185): name it, bar chart or table, rolling or the days it counted, who can
	     see it. The preview below follows every change (a dry run); Save Report sends the previewed values with the
	     preview's key, so a double click saves once. -->
	<!-- While Save Report is being sent the dialog stays open (Esc, the backdrop, Close and Cancel do nothing), so its
	     key isn't lost and a second save can't make the report twice. -->
	<Dialog :open="open" size="2xl" bare @update:open="(v: boolean) => !saving && (open = v)">
		<div class="flex max-h-[calc(100vh-48px)] flex-col text-shell" data-part="vecto.reports.ai.save">
			<div class="flex items-start gap-2.5 border-b border-vecto-line px-4 pb-3 pt-3.5">
				<div class="min-w-0 flex-1">
					<Dialog.Title class="text-[15px] font-semibold tracking-[-0.01em]">
						{{ __("Save as Report") }}
					</Dialog.Title>
					<div class="mt-0.5 text-meta text-vecto-ink-muted">
						{{
							chatTitle
								? __("From the chat “{0}” · made by Vecto AI", [chatTitle])
								: __("From a Vecto AI answer")
						}}
					</div>
				</div>
				<Button
					variant="ghost"
					icon="lucide-x"
					:aria-label="__('Close')"
					:tooltip="__('Close (Esc)')"
					:disabled="saving"
					@click="open = false"
				/>
			</div>

			<div class="flex min-h-0 flex-1 flex-col gap-3 overflow-auto px-4 py-3.5">
				<label class="flex flex-col gap-1">
					<span class="text-meta text-vecto-ink-muted">{{ __("Report Name") }} *</span>
					<TextInput
						v-model="title"
						:aria-label="__('Report Name')"
						maxlength="140"
						data-part="vecto.reports.ai.save.name"
					/>
				</label>

				<div class="flex flex-wrap gap-x-6 gap-y-3">
					<div class="flex flex-col gap-1">
						<span class="text-meta text-vecto-ink-muted">{{ __("Show As") }}</span>
						<TabButtons
							v-model="showAs"
							:options="showOptions"
							:aria-label="__('Show As')"
							data-part="vecto.reports.ai.save.show_as"
						/>
					</div>
					<div v-if="result.spec.date_field && result.range" class="flex flex-col gap-1">
						<span class="text-meta text-vecto-ink-muted">{{ __("Date Range") }}</span>
						<TabButtons
							v-model="range"
							:options="rangeOptions"
							:aria-label="__('Date Range')"
							data-part="vecto.reports.ai.save.range"
						/>
					</div>
				</div>

				<section class="flex flex-col gap-1">
					<h3 class="text-shell font-medium">{{ __("What It Shows") }}</h3>
					<dl
						class="grid grid-cols-[8rem_1fr] gap-x-3 gap-y-1 rounded-4 border border-vecto-line bg-vecto-surface px-3 py-2 text-meta"
						data-part="vecto.reports.ai.save.shows"
					>
						<template v-for="row in shows" :key="row.label">
							<dt class="text-vecto-ink-muted">{{ row.label }}</dt>
							<dd class="text-vecto-ink">{{ row.value }}</dd>
						</template>
					</dl>
					<p class="text-label text-vecto-ink-muted">
						{{
							__(
								"Saves the question, not the numbers. It runs again each time someone opens it, with their permissions.",
							)
						}}
					</p>
				</section>

				<section class="flex flex-col gap-1" data-part="vecto.reports.ai.save.who">
					<h3 class="text-shell font-medium">{{ __("Who Can See It") }}</h3>
					<ShareChips v-model:only-me="onlyMe" v-model:picked="roles" :roles="shareable" />
				</section>

				<section
					class="flex flex-col gap-1.5"
					:aria-busy="flow.state.busy"
					data-part="vecto.reports.ai.save.preview"
				>
					<div class="flex items-center gap-1.5 text-meta font-medium text-vecto-ink-secondary">
						<span class="size-1.5 rounded-full bg-vecto-warning" aria-hidden="true" />
						{{ __("Preview · nothing has been saved yet") }}
					</div>
					<div v-if="rows.length" class="overflow-clip rounded-4 border border-vecto-line">
						<table class="w-full table-fixed border-collapse">
							<thead>
								<tr>
									<th scope="col" :class="[TH, 'w-[34%]']">{{ __("Record") }}</th>
									<th scope="col" :class="TH">{{ __("After Saving") }}</th>
								</tr>
							</thead>
							<tbody>
								<tr v-for="row in rows" :key="row.label">
									<td :class="TD" class="text-vecto-ink-secondary">{{ row.label }}</td>
									<td :class="TD" class="font-medium">{{ row.value }}</td>
								</tr>
							</tbody>
						</table>
					</div>
					<div
						v-else-if="title.trim() && !flow.state.error"
						class="h-24 animate-pulse rounded-4 bg-vecto-line motion-reduce:animate-none"
					/>
				</section>
				<ErrorState v-if="flow.state.error" :error="flow.state.error" />
			</div>

			<div class="flex items-center gap-2 border-t border-vecto-line bg-vecto-surface px-4 py-2.5">
				<span class="flex-1" />
				<Button :label="__('Cancel')" :disabled="saving" @click="open = false" />
				<Button
					variant="solid"
					:label="__('Save Report')"
					:disabled="!canSave"
					:loading="saving"
					data-part="vecto.reports.ai.save.confirm"
					@click="confirm"
				/>
			</div>
		</div>
	</Dialog>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue"
import { Button, Dialog, TabButtons, TextInput, toast } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import ShareChips from "@/components/reports/ShareChips.vue"
import { get } from "@/api"
import {
	SAVE,
	SEARCH,
	countedText,
	descriptionRows,
	isRolling,
	periodLabel,
	previewLabel,
	previewValue,
	rangeText,
	specToSave,
	suggestedName,
	type ReportResult,
	type SavedReportList,
} from "@/modules/aiReports"
import { createWriteFlow } from "@/writeFlow"
import { __ } from "@/translate"

const props = defineProps<{
	result: ReportResult
	conversation: string | null
	message: string | null
	chatTitle?: string | null
}>()
const emit = defineEmits<{ saved: [report: string] }>()
const open = defineModel<boolean>("open", { default: false })

const TH =
	"border-b border-vecto-line bg-vecto-surface px-2.5 py-1.75 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "border-b border-vecto-line px-2.5 py-1.75 [tr:last-child>&]:border-b-0"

const title = ref(suggestedName(props.result))
const showAs = ref<"table" | "bar">(props.result.show_as)
// A fixed range in the answer stays fixed: there's no rolling one to offer.
const rollingAsked = isRolling(props.result.spec)
const range = ref<"rolling" | "fixed">(rollingAsked ? "rolling" : "fixed")
const onlyMe = ref(true)
const roles = ref<string[]>([])
const shareable = ref<string[]>([])

const showOptions = [
	{ label: __("Bar Chart"), value: "bar" },
	{ label: __("Table"), value: "table" },
]
const rangeOptions = computed(() => [
	...(rollingAsked ? [{ label: periodLabel(props.result.spec.period), value: "rolling" }] : []),
	{ label: rangeText(props.result.range), value: "fixed" },
])

const spec = computed(() => specToSave(props.result, range.value === "rolling", showAs.value))
const shows = computed(() => {
	const rows = descriptionRows(props.result.description)
	if (range.value === "fixed" && rollingAsked)
		rows[1] = { label: __("Period"), value: countedText(props.result) }
	return rows
})

const args = computed(() => ({
	values: {
		title: title.value.trim(),
		spec: spec.value,
		only_me: onlyMe.value,
		roles: onlyMe.value ? [] : [...roles.value].sort(),
		conversation: props.conversation,
		message: props.message,
	},
}))
const wanted = computed(() => JSON.stringify(args.value))

const flow = ref(createWriteFlow(SAVE))
const previewed = ref<string | null>(null) // the values the preview on screen answers
const saving = ref(false)

// Only the preview of what is picked now: after a change, the old one would show the wrong name or audience.
const rows = computed(() =>
	(previewed.value === wanted.value ? (flow.value.state.preview?.preview?.changes ?? []) : []).map((c) => ({
		label: previewLabel(c.field),
		value: previewValue(c.field, c.to),
	})),
)

// Save only what the preview on screen shows: after a change, wait for its new preview.
const canSave = computed(
	() =>
		!!title.value.trim() &&
		flow.value.state.step === "preview" &&
		!flow.value.state.busy &&
		previewed.value === wanted.value,
)

let timer: ReturnType<typeof setTimeout> | undefined
async function preview() {
	const shown = flow.value
	if (shown.state.busy) return // runs again when it's done (below)
	const asked = wanted.value
	if (!title.value.trim()) {
		previewed.value = null
		return
	}
	await shown.runPreview(args.value)
	if (shown !== flow.value) return
	previewed.value = shown.state.error ? null : asked
	if (asked !== wanted.value) void preview()
}

watch(wanted, () => {
	previewed.value = null
	clearTimeout(timer)
	timer = setTimeout(() => void preview(), 300)
})
onBeforeUnmount(() => clearTimeout(timer))

watch(
	open,
	async (isOpen) => {
		if (!isOpen) return
		// A save whose answer was lost keeps its flow, so the next try sends the same key and can't save it twice.
		if (!flow.value.state.uncertain) flow.value = createWriteFlow(SAVE)
		void preview()
		try {
			const list = await get<SavedReportList>(SEARCH, { limit: 1 })
			shareable.value = list.shareable_roles
		} catch {
			shareable.value = [] // Only Me still works
		}
	},
	{ immediate: true },
)

async function confirm() {
	if (!canSave.value) return
	saving.value = true
	try {
		await flow.value.confirm()
	} finally {
		saving.value = false
	}
	const { step, result } = flow.value.state
	if (step === "done" && result) {
		toast.success(__("Saved to Reports · From Vecto AI."))
		emit("saved", String(result.report))
		open.value = false
	} else if (previewed.value !== wanted.value) void preview() // edited while it was saving: preview that now
}
</script>
