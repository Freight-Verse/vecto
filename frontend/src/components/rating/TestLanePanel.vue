<template>
	<!-- Test a Lane (brief 0041 part 1b, boards 68, 241): the same rate lookup quotes and new loads use, on this sheet.
	     Zip lines are checked first, then state, then zone; the most specific matching line wins. No match means no
	     price: the lane is priced by hand. -->
	<aside
		class="flex w-[20rem] shrink-0 flex-col gap-3 overflow-y-auto border-l border-vecto-line bg-vecto-paper p-3.5"
		:aria-label="__('Test a Lane')"
		data-part="vecto.rating.test_lane"
	>
		<div>
			<h2 class="font-semibold">{{ __("Test a Lane") }}</h2>
			<p class="mt-0.5 text-label text-vecto-ink-muted">
				{{ __("Runs the same rate lookup that quotes and new loads use.") }}
			</p>
		</div>
		<div v-for="end in ENDS" :key="end.key" class="flex flex-col gap-1">
			<span :class="LBL">{{ end.label }}</span>
			<div class="grid grid-cols-[1fr_64px] gap-2">
				<TextInput
					v-model="ends[end.key].zip"
					inputmode="numeric"
					:placeholder="__('Zip, like 75247')"
					:aria-label="__('{0} Zip', [end.label])"
				/>
				<TextInput
					v-model="ends[end.key].state"
					:placeholder="__('State')"
					maxlength="2"
					:aria-label="__('{0} State', [end.label])"
				/>
			</div>
		</div>
		<div class="grid grid-cols-2 gap-2">
			<label class="flex min-w-0 flex-col gap-1">
				<span :class="LBL">{{ __("Equipment") }}</span>
				<LinkValue
					:label="__('Equipment')"
					doctype="Equipment Type"
					title-field="equipment_name"
					:model-value="equipment"
					:title="equipment"
					@update:model-value="(v: string) => (equipment = v || '')"
				/>
			</label>
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Mode") }}</span>
				<Select v-model="mode" :options="modes" />
			</label>
		</div>
		<div class="grid grid-cols-2 gap-2">
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Miles") }}</span>
				<TextInput v-model="miles" inputmode="decimal" :placeholder="__('For Per Mile')" />
			</label>
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Weight (lb)") }}</span>
				<TextInput v-model="weight" inputmode="decimal" :placeholder="__('For Per CWT')" />
			</label>
		</div>
		<label v-if="sheet.party_type === 'Customer'" class="flex min-w-0 flex-col gap-1">
			<span :class="LBL">{{ __("Carrier") }}</span>
			<LinkValue
				:label="__('Carrier')"
				doctype="Carrier"
				title-field="carrier_name"
				:model-value="carrier"
				:title="carrierTitle"
				@update:model-value="(v: string, t: string) => ((carrier = v), (carrierTitle = t))"
			/>
			<span class="text-label text-vecto-ink-muted">{{
				__("Optional: also price the carrier side")
			}}</span>
		</label>

		<div
			v-if="!sheet.lines.length"
			class="rounded-4 border border-vecto-line bg-vecto-raised p-3 text-vecto-ink-muted"
		>
			{{ __("Add a line to test it here.") }}
		</div>
		<div
			v-else-if="!args"
			class="rounded-4 border border-vecto-line bg-vecto-raised p-3 text-meta text-vecto-ink-muted"
		>
			{{ __("Enter a zip or state for both ends and pick the equipment.") }}
		</div>
		<ErrorState v-else-if="error" :error="error" />
		<div
			v-else-if="result"
			class="flex flex-col gap-3 rounded-4 border border-vecto-line bg-vecto-raised p-3"
			:aria-busy="loading"
			aria-live="polite"
		>
			<ol class="flex flex-col gap-2.5">
				<li v-for="(step, i) in result.steps" :key="step.level" class="flex items-start gap-2.5">
					<span
						class="flex size-5 shrink-0 items-center justify-center rounded-full border text-label"
						:class="
							step.state === 'matched'
								? 'border-vecto-success-tint bg-vecto-success-tint text-vecto-success-ink'
								: 'border-vecto-line text-vecto-ink-muted'
						"
						aria-hidden="true"
					>
						<span v-if="step.state === 'matched'" class="lucide-check size-3" />
						<span v-else-if="step.state === 'not_checked'">{{ i + 1 }}</span>
						<span v-else class="lucide-minus size-3" />
					</span>
					<span class="min-w-0">
						<span class="block font-medium">{{ stepTitle(step) }}</span>
						<span class="block text-label text-vecto-ink-muted">{{ stepText(step) }}</span>
					</span>
				</li>
			</ol>
			<dl class="grid grid-cols-[96px_1fr] gap-y-1.5 border-t border-vecto-line pt-3 text-meta">
				<template v-for="row in details" :key="row.label">
					<dt class="text-vecto-ink-muted">{{ row.label }}</dt>
					<dd class="min-w-0 tabular-nums" :class="row.strong && 'font-semibold'">
						{{ row.value }}
					</dd>
				</template>
			</dl>
			<p v-if="message" class="text-meta text-vecto-warning-ink" role="status">{{ message }}</p>
		</div>
		<div v-else-if="loading" class="h-40 animate-pulse rounded-4 bg-vecto-line" aria-busy="true" />
	</aside>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue"
import { Select, TextInput } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import LinkValue from "@/components/list/LinkValue.vue"
import { ApiError, get } from "@/api"
import { formatAmount } from "@/list/format"
import {
	laneArgs,
	needsText,
	percentText,
	stepText,
	stepTitle,
	type LaneEnd,
	type LaneTest,
	type RateSheetDetail,
} from "@/modules/rateSheets"
import { __ } from "@/translate"

const props = defineProps<{ sheet: RateSheetDetail }>()

const LBL = "text-meta text-vecto-ink-muted"
const ENDS = [
	{ key: "origin", label: __("Origin") },
	{ key: "destination", label: __("Destination") },
] as const

const ends = reactive<Record<"origin" | "destination", LaneEnd>>({
	origin: { zip: "", state: "" },
	destination: { zip: "", state: "" },
})
const equipment = ref("")
const mode = ref(props.sheet.options.mode[0] ?? "FTL")
const miles = ref("")
const weight = ref("")
const carrier = ref("")
const carrierTitle = ref("")
const modes = computed(() => props.sheet.options.mode.map((m) => ({ label: __(m), value: m })))

// A first lane to try: the sheet's first line, so the panel shows a match right away.
watch(
	() => props.sheet.name,
	() => {
		const first = props.sheet.lines[0]
		const fill = (type: string | undefined, value: string | undefined): LaneEnd => ({
			zip: type === "Zip" ? (value ?? "") : "",
			state: type === "State" ? (value ?? "") : "",
		})
		Object.assign(ends.origin, fill(first?.origin_type, first?.origin_value))
		Object.assign(ends.destination, fill(first?.destination_type, first?.destination_value))
		equipment.value = first?.equipment_type ?? ""
		mode.value = first?.mode ?? props.sheet.options.mode[0] ?? "FTL"
	},
	{ immediate: true },
)

const args = computed(() => {
	const a = laneArgs(
		props.sheet.name,
		ends.origin,
		ends.destination,
		equipment.value,
		mode.value,
		miles.value,
		weight.value,
	)
	if (a && carrier.value) a.carrier = carrier.value
	return a
})

const result = ref<LaneTest | null>(null)
const error = ref<ApiError | null>(null)
const loading = ref(false)
let ticket = 0
let timer: ReturnType<typeof setTimeout> | undefined
// Typing re-runs the test after a pause; only the latest answer lands, and a test of an older sheet version is
// dropped once the sheet changes.
watch(
	[args, () => props.sheet.modified],
	() => {
		clearTimeout(timer)
		const mine = ++ticket
		if (!args.value || !props.sheet.lines.length) {
			result.value = null
			error.value = null
			loading.value = false
			return
		}
		loading.value = true
		timer = setTimeout(() => void run(mine, args.value!), 300)
	},
	{ immediate: true, deep: true },
)
async function run(mine: number, a: Record<string, unknown>) {
	try {
		const got = await get<LaneTest>("vecto.api.rate_sheet.test_lane", a)
		if (mine !== ticket) return
		result.value = got
		error.value = null
	} catch (e) {
		if (mine !== ticket) return
		error.value = e instanceof ApiError ? e : new ApiError([{ code: "LOAD_FAILED", message: String(e) }])
	} finally {
		if (mine === ticket) loading.value = false
	}
}

const money = (v: number | null | undefined, currency?: string | null) =>
	v === null || v === undefined ? "—" : formatAmount(v, currency ?? result.value?.currency ?? null)
const details = computed(() => {
	const r = result.value
	if (!r) return []
	const rows: { label: string; value: string; strong?: boolean }[] = [
		{
			label: __("Line"),
			value: r.line
				? `${__("Line {0}", [r.line.idx])} · ${__(r.line.rate_unit)}`
				: __("No matching line"),
		},
		{
			label: props.sheet.party_type === "Carrier" ? __("Buy Rate") : __("Sell Rate"),
			value: `${money(r.linehaul)}${r.min_applied ? ` · ${__("min charge")}` : ""}`,
		},
		{
			label: props.sheet.party_type === "Carrier" ? __("FSC Buy") : __("FSC Sell"),
			value: r.fuel === null ? "—" : `${money(r.fuel)} · ${percentText(r.fuel_percent)}`,
		},
		{
			label: props.sheet.party_type === "Carrier" ? __("Total Buy") : __("Total Sell"),
			value: money(r.total),
			strong: true,
		},
	]
	const side = r.carrier_side
	if (side)
		rows.push({
			label: __("Carrier Side"),
			value: side.matched
				? __("{0} buy · {1}", [money(side.total, side.currency), side.sheet?.rate_sheet_number ?? ""])
				: side.reason || __("No carrier sheet matches"),
		})
	return rows
})
// Why there is no price yet: no line at any level (priced by hand), or what the matched line still needs.
const message = computed(() => {
	const r = result.value
	if (!r) return null
	if (!r.matched) return r.reason || __("No line matches: this lane is priced by hand.")
	return (
		needsText(r.needs) ??
		(r.in_force ? null : __("This sheet isn't pricing today: it shows the rates it holds."))
	)
})
</script>
