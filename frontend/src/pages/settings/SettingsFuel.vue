<template>
	<!-- Settings · Fuel Surcharge (brief 0041 part 1b, board 69): the active FSC table, the diesel price that picks its
	     row, the last weeks' prices and how many open loads carry a surcharge. The weekly price is entered here (an
	     automatic reading comes with Integrations). Every change previews first. -->
	<SettingsFrame
		page="settings-fuel"
		part="vecto.settings.fuel"
		:title="__('Fuel Surcharge')"
		:description="__('Diesel price bands and the surcharge each one adds, as a percent of linehaul')"
	>
		<template #actions>
			<Button
				v-if="data?.can_enter_price"
				:label="__('Enter Diesel Price')"
				@click="priceOpen = true"
			/>
		</template>

		<div v-if="loading && !data" class="h-40 animate-pulse rounded-4 bg-vecto-line" aria-busy="true" />
		<ErrorState v-else-if="error && !data" :error="error" @retry="load" />
		<div v-else-if="data" class="flex flex-col gap-3">
			<div class="grid grid-cols-2 gap-3 xl:grid-cols-4" data-part="vecto.settings.fuel.stats">
				<div
					v-for="s in stats"
					:key="s.label"
					class="rounded-4 border border-vecto-line bg-vecto-raised px-3 py-2.5"
				>
					<div class="text-label text-vecto-ink-muted">{{ s.label }}</div>
					<div class="text-[16px] font-semibold tabular-nums">{{ s.value }}</div>
					<div class="text-label text-vecto-ink-muted">{{ s.note }}</div>
				</div>
			</div>

			<div class="grid grid-cols-1 gap-3 xl:grid-cols-[1fr_320px]">
				<section
					class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
					data-part="vecto.settings.fuel.table"
				>
					<div class="flex items-center gap-2 px-3.5 py-2.5">
						<h2 class="flex-1 font-semibold">
							{{
								editing
									? editing.name
										? __("Edit {0}", [editing.table_name])
										: __("New FSC Table")
									: data.table
										? __("FSC Table · {0}", [data.table.table_name])
										: __("FSC Table")
							}}
						</h2>
						<template v-if="!editing">
							<!-- Every table can be opened: one saved without "Make It the Active Table" stays reachable. -->
							<Select
								v-if="data.tables.length > 1"
								:model-value="data.table?.name"
								:options="tableOptions"
								:aria-label="__('FSC Table')"
								class="w-56"
								@update:model-value="openTable"
							/>
							<ToneBadge
								v-if="data.table"
								:label="data.table.is_active ? __('Active') : __('Inactive')"
								:tone="data.table.is_active ? 'success' : 'neutral'"
							/>
							<Button
								v-if="data.can_edit && data.table"
								:label="__('Edit Table')"
								@click="edit(data.table)"
							/>
							<Button v-if="data.can_edit" :label="__('New Table')" @click="edit(null)" />
						</template>
					</div>

					<!-- Editing: the name, from when it applies, and its bands. -->
					<div v-if="editing" class="flex flex-col gap-3 border-t border-vecto-line px-3.5 py-3">
						<div class="grid grid-cols-2 gap-3">
							<label class="flex flex-col gap-1">
								<span :class="LBL">{{ __("Table Name") }} *</span>
								<TextInput v-model="tableName" />
							</label>
							<label class="flex flex-col gap-1">
								<span :class="LBL">{{ __("Effective From") }}</span>
								<DatePicker v-model="effective" />
							</label>
						</div>
						<table class="w-full border-collapse">
							<thead>
								<tr>
									<th scope="col" :class="[TH, 'text-right']">
										{{ __("Diesel From ($/gal)") }}
									</th>
									<th scope="col" :class="[TH, 'text-right']">
										{{ __("Diesel To ($/gal)") }}
									</th>
									<th scope="col" :class="[TH, 'text-right']">{{ __("Surcharge (%)") }}</th>
									<th scope="col" :class="TH">
										<span class="sr-only">{{ __("Remove") }}</span>
									</th>
								</tr>
							</thead>
							<tbody>
								<tr v-for="(b, i) in bands" :key="i">
									<td :class="TD">
										<TextInput
											v-model="b.low"
											inputmode="decimal"
											class="text-right"
											:aria-label="__('Row {0} Diesel From', [i + 1])"
										/>
									</td>
									<td :class="TD">
										<TextInput
											v-model="b.high"
											inputmode="decimal"
											class="text-right"
											:aria-label="__('Row {0} Diesel To', [i + 1])"
										/>
									</td>
									<td :class="TD">
										<TextInput
											v-model="b.rate"
											inputmode="decimal"
											class="text-right"
											:aria-label="__('Row {0} Surcharge', [i + 1])"
										/>
									</td>
									<td :class="[TD, 'w-10']">
										<Button
											variant="ghost"
											icon="lucide-x"
											:aria-label="__('Remove Row {0}', [i + 1])"
											:tooltip="__('Remove Row')"
											@click="bands.splice(i, 1)"
										/>
									</td>
								</tr>
							</tbody>
						</table>
						<div class="flex items-center gap-2">
							<Button :label="__('Add Row')" @click="addRow" />
							<span
								v-if="bandCheck.error"
								class="text-label text-vecto-danger-ink"
								role="alert"
							>
								{{ bandCheck.error }}
							</span>
						</div>
						<label v-if="!editing.is_active" class="flex items-start gap-2.5">
							<Switch v-model="activate" />
							<span>
								<span class="font-medium">{{ __("Make It the Active Table") }}</span>
								<span class="block text-label text-vecto-ink-muted">
									{{ __("Only one table is active: the active one now turns off.") }}
								</span>
							</span>
						</label>
						<div class="flex justify-end gap-2 border-t border-vecto-line pt-3">
							<Button :label="__('Cancel')" @click="editing = null" />
							<Button
								variant="solid"
								:label="__('Save Table')"
								:disabled="!tableName.trim() || !!bandCheck.error || !bands.length"
								@click="saving = true"
							/>
						</div>
					</div>

					<template v-else-if="data.table && data.table.rows.length">
						<table class="w-full border-collapse">
							<thead>
								<tr>
									<th scope="col" :class="[TH, 'text-right']">
										{{ __("Diesel From ($/gal)") }}
									</th>
									<th scope="col" :class="[TH, 'text-right']">
										{{ __("Diesel To ($/gal)") }}
									</th>
									<th scope="col" :class="[TH, 'text-right']">{{ __("Surcharge") }}</th>
									<th scope="col" :class="TH">{{ __("Applies Now") }}</th>
								</tr>
							</thead>
							<tbody>
								<tr
									v-for="r in data.table.rows"
									:key="r.idx"
									:class="r.current && 'bg-vecto-warning-tint'"
								>
									<td :class="[TD, 'text-right tabular-nums']">
										{{ dieselText(r.diesel_price_low) }}
									</td>
									<td :class="[TD, 'text-right tabular-nums']">
										{{ dieselText(r.diesel_price_high) }}
									</td>
									<td :class="[TD, 'text-right tabular-nums']">
										{{ percentText(r.surcharge_rate) }}
									</td>
									<td :class="TD">
										<ToneBadge
											v-if="r.current"
											:label="__('Current price')"
											tone="warning"
										/>
									</td>
								</tr>
							</tbody>
						</table>
					</template>
					<EmptyState
						v-else
						:title="__('No Fuel Surcharge Table Yet')"
						:description="
							__(
								'Add diesel price bands and the surcharge each one adds. New quotes and loads use the active table.',
							)
						"
					/>
				</section>

				<div class="flex flex-col gap-3">
					<section
						class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-2.5"
						data-part="vecto.settings.fuel.prices"
					>
						<h2 class="mb-2 font-semibold">
							{{ __("Diesel Price, Last {0} Weeks", [bars.length || 10]) }}
						</h2>
						<p v-if="!bars.length" class="text-meta text-vecto-ink-muted">
							{{ __("No prices entered yet.") }}
						</p>
						<template v-else>
							<div class="flex h-20 items-end gap-1.5" role="img" :aria-label="barsLabel">
								<div
									v-for="(b, i) in bars"
									:key="b.date"
									class="flex-1 rounded-t-1"
									:class="i === bars.length - 1 ? 'bg-vecto-ink' : 'bg-vecto-line'"
									:style="{ height: `${Math.round(b.height * 100)}%` }"
									:title="`${formatDate(b.date)} · ${dieselText(b.price)}`"
								/>
							</div>
							<div class="mt-1.5 flex justify-between text-label text-vecto-ink-muted">
								<span>{{ formatDate(bars[0].date) }} · {{ dieselText(bars[0].price) }}</span>
								<span
									>{{ formatDate(bars[bars.length - 1].date) }} ·
									{{ dieselText(bars[bars.length - 1].price) }}</span
								>
							</div>
						</template>
					</section>
					<section class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-2.5">
						<h2 class="mb-1.5 font-semibold">{{ __("How It Works") }}</h2>
						<div class="flex flex-col gap-2 text-vecto-ink-secondary">
							<p>
								{{
									__(
										"Each week's diesel price picks the row it falls in, which sets the surcharge as a percent of linehaul for new quotes and loads.",
									)
								}}
							</p>
							<p>
								{{
									__(
										"Only one FSC table is active. Activating another one turns this one off.",
									)
								}}
							</p>
							<p>{{ __("Loads already in Billing keep the surcharge they had.") }}</p>
						</div>
					</section>
				</div>
			</div>
		</div>

		<WritePreviewDialog
			v-if="editing && saving"
			v-model:open="saving"
			method="vecto.api.fuel.save_table"
			:args="{
				name: editing.name || undefined,
				values: {
					table_name: tableName.trim(),
					effective_date: effective || null,
					rows: bandCheck.rows,
				},
				activate,
				modified: editing.modified || undefined,
			}"
			:title="editing.name ? __('Save {0}', [editing.table_name]) : __('Add FSC Table')"
			:subtitle="__('Loads already in Billing keep their surcharge.')"
			:confirm-label="__('Save Table')"
			:label="tableLabel"
			:show="tableShow"
			@done="onSaved"
		>
			<template #preview="{ result }">
				<PreviewNotes :notes="(result?.notes as string[] | undefined) ?? []" />
			</template>
		</WritePreviewDialog>
		<WritePreviewDialog
			v-model:open="priceOpen"
			method="vecto.api.fuel.set_price"
			:args="{ price_date: priceDate, price: parseRate(price) ?? 0 }"
			:title="__('Enter Diesel Price')"
			:subtitle="
				__('The week\'s on-highway diesel price picks the surcharge row for new quotes and loads.')
			"
			:confirm-label="__('Save Price')"
			:disabled="!priceDate || !(parseRate(price) ?? 0)"
			:label="() => __('Diesel Price')"
			:show="(_f: string, v: unknown) => (v === null || v === undefined ? '—' : dieselText(Number(v)))"
			@done="onPriceSaved"
		>
			<div class="grid grid-cols-2 gap-3">
				<label class="flex flex-col gap-1">
					<span :class="LBL">{{ __("Week Of") }} *</span>
					<DatePicker v-model="priceDate" />
				</label>
				<label class="flex flex-col gap-1">
					<span :class="LBL">{{ __("Price ($/gal)") }} *</span>
					<TextInput
						v-model="price"
						inputmode="decimal"
						class="text-right"
						:placeholder="__('3.71')"
					/>
				</label>
			</div>
			<template #preview="{ result }">
				<PreviewNotes :notes="(result?.notes as string[] | undefined) ?? []" />
			</template>
		</WritePreviewDialog>
	</SettingsFrame>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue"
import { Button, DatePicker, Select, Switch, TextInput, toast } from "frappe-ui"
import EmptyState from "@/components/EmptyState.vue"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import PreviewNotes from "@/components/rating/PreviewNotes.vue"
import SettingsFrame from "@/components/settings/SettingsFrame.vue"
import { get, type ApiError } from "@/api"
import type { WriteResult } from "@/writeFlow"
import { formatDate, formatNumber } from "@/list/format"
import {
	bandRows,
	dieselText,
	parseRate,
	percentText,
	priceBars,
	type BandDraft,
	type FuelData,
} from "@/modules/rateSheets"
import { useLive } from "@/realtime"
import { __ } from "@/translate"

type Editing = { name: string; table_name: string; is_active: number; modified: string }

const LBL = "text-meta text-vecto-ink-muted"
const TH =
	"border-y border-vecto-line bg-vecto-surface px-2.5 py-1.75 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "border-b border-vecto-line px-2.5 py-1.5 [tr:last-child>&]:border-b-0"

const data = ref<FuelData | null>(null)
const loading = ref(false)
const error = ref<ApiError | null>(null)
const editing = ref<Editing | null>(null)
const saving = ref(false)
const tableName = ref("")
const effective = ref("")
const bands = ref<BandDraft[]>([])
const activate = ref(false)
const priceOpen = ref(false)
const priceDate = ref("")
const price = ref("")

const bandCheck = computed(() => bandRows(bands.value))
const bars = computed(() => priceBars(data.value?.prices ?? []))
const barsLabel = computed(() =>
	bars.value.map((b) => `${formatDate(b.date)} ${dieselText(b.price)}`).join(", "),
)

const stats = computed(() => {
	const d = data.value
	if (!d) return []
	return [
		{
			label: __("Diesel Price"),
			value: d.fuel.price === null ? "—" : `${dieselText(d.fuel.price)} / ${__("gal")}`,
			note: d.fuel.price_date
				? __("Week of {0}", [formatDate(d.fuel.price_date)])
				: __("Not entered yet"),
		},
		{
			label: __("Surcharge Now"),
			value: percentText(d.fuel.percent),
			note: d.fuel.percent === null ? d.fuel.reason || __("No row applies") : __("of linehaul"),
		},
		{
			label: __("Next Update"),
			value: d.next_update ? formatDate(d.next_update) : "—",
			note: __("entered by hand each week"),
		},
		{
			label: __("Loads Using It"),
			value: formatNumber(d.loads_using),
			note: __("open loads with a fuel surcharge"),
		},
	]
})

// The table on screen; null is the active one. Live refreshes keep it.
const shownTable = ref<string | null>(null)
const tableOptions = computed(() =>
	(data.value?.tables ?? []).map((t) => ({
		value: t.name,
		label: t.is_active ? __("{0} · Active", [t.table_name]) : t.table_name,
	})),
)
function openTable(value: unknown) {
	const name = typeof value === "string" ? value : ""
	if (!name || name === data.value?.table?.name) return
	shownTable.value = name
	void load()
}

// Only the latest read lands: a slow earlier one (a live refresh) can't replace it.
let ticket = 0
async function load() {
	const mine = ++ticket
	loading.value = true
	try {
		const got = await get<FuelData>(
			"vecto.api.fuel.get",
			shownTable.value ? { table: shownTable.value } : {},
		)
		if (mine !== ticket) return
		data.value = got
		error.value = null
	} catch (e) {
		if (mine !== ticket) return
		// The table on screen was deleted: go back to the active one.
		if (shownTable.value && (e as ApiError).status === 404) {
			shownTable.value = null
			return void load()
		}
		error.value = e as ApiError
	} finally {
		if (mine === ticket) loading.value = false
	}
}

function edit(table: FuelData["table"] | null) {
	editing.value = table
		? {
				name: table.name,
				table_name: table.table_name,
				is_active: table.is_active,
				modified: table.modified,
			}
		: { name: "", table_name: "", is_active: 0, modified: "" }
	tableName.value = table?.table_name ?? ""
	effective.value = table?.effective_date ?? ""
	bands.value = (table?.rows ?? []).map((r) => ({
		low: String(r.diesel_price_low),
		high: String(r.diesel_price_high),
		rate: String(r.surcharge_rate),
	}))
	if (!bands.value.length) addRow()
	activate.value = !table && !data.value?.table
}
// A new row starts a cent above the highest band, so the next band follows on.
function addRow() {
	const highs = bands.value.map((b) => parseRate(b.high)).filter((v): v is number => v !== null)
	const low = highs.length ? Math.round((Math.max(...highs) + 0.01) * 100) / 100 : null
	bands.value.push({ low: low === null ? "" : low.toFixed(2), high: "", rate: "" })
}

watch(priceOpen, (isOpen) => {
	if (!isOpen) return
	// Today in the browser's own calendar, not UTC: the server refuses a date in the future.
	const now = new Date()
	priceDate.value = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`
	price.value = ""
})

const TABLE_LABELS: Record<string, string> = {
	table_name: __("Table Name"),
	effective_date: __("Effective From"),
	row: __("Row"),
	is_active: __("Active"),
}
const tableLabel = (field: string) => TABLE_LABELS[field] ?? field
function tableShow(field: string, value: unknown): string {
	if (value === null || value === undefined || value === "") return "—"
	if (field === "is_active") return value ? __("Active") : __("Inactive")
	if (field === "effective_date") return formatDate(String(value))
	return String(value)
}

async function onSaved(result: WriteResult) {
	toast.success(__("Fuel surcharge table saved"))
	const saved = (result as { table?: unknown }).table
	if (typeof saved === "string" && saved) shownTable.value = saved // stays on screen, active or not
	saving.value = false
	editing.value = null
	await load()
}
async function onPriceSaved() {
	toast.success(__("Diesel price saved"))
	priceOpen.value = false
	await load()
}

onMounted(load)
useLive(load, () => ({ doctypes: ["FSC Table", "Diesel Price"] }))
</script>
