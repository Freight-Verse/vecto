<template>
	<!-- Report view (canvas board 12): Margin by Customer over the list's search and filters. Subtotals and the total
	     come from vecto.api.load.summary, so they cover every filtered load, not only the rows shown. -->
	<div class="flex min-h-0 min-w-0 flex-1 flex-col bg-vecto-raised">
		<div
			class="flex h-9 shrink-0 items-center gap-2.5 border-b border-vecto-line bg-vecto-surface px-3 text-meta text-vecto-ink-secondary"
		>
			<span>
				<b class="font-semibold text-vecto-ink">{{ __("Margin by Customer") }}</b>
				· {{ __("Grouped by Customer") }} · {{ __("Sum of Customer Rate, Carrier Cost, Margin") }}
			</span>
			<span class="flex-1" />
			<Button
				:label="showChart ? __('Hide Chart') : __('Show Chart')"
				:aria-pressed="showChart"
				:disabled="!summary?.groups.length || !oneCurrency"
				:tooltip="
					oneCurrency ? undefined : __('The chart needs loads in one currency. Filter by currency.')
				"
				@click="showChart = !showChart"
			/>
			<Button :label="__('Export')" :disabled="!rows.length" @click="exportCsv" />
		</div>

		<div class="min-h-0 flex-1 overflow-auto">
			<div
				v-if="showChart && oneCurrency && summary?.groups.length"
				class="h-[190px] border-b border-vecto-line px-4 pb-2 pt-3"
			>
				<BarChart
					:data="chartData"
					x="customer"
					:y="['margin']"
					:y-axis="{ format: (v: number) => formatMoney(v, summary?.total.currency || currency) }"
					:series-config="{ margin: { label: __('Margin') } }"
					:title="__('Margin per Customer')"
				/>
			</div>

			<div
				v-if="error"
				role="alert"
				class="m-6 flex items-center gap-3 rounded-4 bg-vecto-danger-tint px-4 py-3.5 text-vecto-danger-ink"
			>
				<span class="flex-1"
					><b>{{ __("Couldn't load the report.") }}</b> {{ error.errors[0]?.message }}</span
				>
				<Button :label="__('Retry')" @click="load()" />
			</div>
			<table v-else class="w-full min-w-[900px] table-fixed border-separate border-spacing-0">
				<thead>
					<tr>
						<th
							v-for="col in COLUMNS"
							:key="col.label"
							scope="col"
							:class="[TH, col.width, col.right ? 'text-right' : 'text-left']"
						>
							{{ col.label }}
						</th>
					</tr>
				</thead>
				<tbody v-if="loading && !rows.length">
					<tr v-for="i in 8" :key="i">
						<td v-for="col in COLUMNS" :key="col.label" :class="TD">
							<span class="block h-3 w-3/4 animate-pulse rounded-1 bg-vecto-line" />
						</td>
					</tr>
				</tbody>
				<tbody v-else>
					<template v-for="group in tableGroups" :key="group.key">
						<tr class="bg-vecto-surface">
							<td :class="[TD, 'font-semibold']" class="overflow-visible" colspan="3">
								{{ group.title || __("No Customer") }} · {{ group.count }}
							</td>
							<td :class="[TD, NUM, 'font-semibold']">{{ parts(group, "total_sell") }}</td>
							<td :class="[TD, NUM, 'font-semibold']">{{ parts(group, "total_buy") }}</td>
							<td :class="[TD, NUM, 'font-semibold']">{{ parts(group, "margin") }}</td>
							<td :class="[TD, NUM, 'font-semibold']">{{ pct(group) }}</td>
						</tr>
						<tr
							v-for="row in group.rows"
							:key="row.name"
							class="cursor-pointer hover:bg-vecto-hover"
							:class="activeKey === row.name ? 'bg-vecto-hover' : ''"
							:aria-current="activeKey === row.name || undefined"
							@click="emit('preview', row)"
						>
							<td :class="[TD, 'font-mono text-meta font-medium']">{{ row.load_number }}</td>
							<td :class="TD" :title="lane(row)">{{ lane(row) }}</td>
							<td :class="TD">{{ formatDay(row.delivery_date) }}</td>
							<td :class="[TD, NUM]">{{ money(row.total_sell, row) }}</td>
							<td :class="[TD, NUM]">{{ money(row.total_buy, row) }}</td>
							<td :class="[TD, NUM]">{{ money(row.margin, row) }}</td>
							<td :class="[TD, NUM]">{{ formatPercent(row.margin_pct) }}</td>
						</tr>
					</template>
				</tbody>
				<tfoot v-if="summary && summary.total.count">
					<tr>
						<td :class="[FT]" colspan="3">
							{{ __("Total · {0} Loads", [summary.total.count]) }}
						</td>
						<td :class="[FT, NUM]">{{ parts(summary.total, "total_sell") }}</td>
						<td :class="[FT, NUM]">{{ parts(summary.total, "total_buy") }}</td>
						<td :class="[FT, NUM]">{{ parts(summary.total, "margin") }}</td>
						<td :class="[FT, NUM]">{{ pct(summary.total) }}</td>
					</tr>
				</tfoot>
			</table>
			<p v-if="truncated" class="px-3 py-2 text-meta text-vecto-ink-muted">
				{{
					__(
						"Showing the first {0} loads. Subtotals and the total include every load that matches.",
						[rows.length],
					)
				}}
			</p>
			<EmptyState
				v-if="!loading && !error && summary && !summary.total.count"
				:title="__('No Loads to Report')"
				:text="__('The report counts loads with a carrier cost. Try another search or filter.')"
			/>
		</div>
	</div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { Button } from "frappe-ui"
import { BarChart } from "frappe-ui/charts"
import EmptyState from "@/components/EmptyState.vue"
import { ApiError, get } from "@/api"
import { downloadCsv, toCsv } from "@/list/csv"
import { formatDay, formatMoney, formatMoneyParts, formatPercent, type CurrencyPart } from "@/list/format"
import { __ } from "@/translate"
import type { LoadRow, SearchResult } from "@/types"

export type SummaryRow = {
	count: number
	// Set only when one currency covers the row; else null and `by_currency` has the amounts (brief 0018).
	currency: string | null
	total_sell: number | null
	total_buy: number | null
	margin: number | null
	margin_pct: number | null
	by_currency: (CurrencyPart & { count: number; margin_pct: number })[]
}
export type LoadSummaryResult = {
	groups: (SummaryRow & { key: string | null; title: string | null })[]
	total: SummaryRow
}

const props = defineProps<{
	searchArgs: Record<string, unknown> // the list's query and filters
	currency: string | null
	activeKey?: string | null
}>()
const emit = defineEmits<{ preview: [row: LoadRow] }>()

const PAGE = 50
const MAX_ROWS = 500 // rows shown; subtotals and the total always cover every match

const TH =
	"sticky top-0 z-10 h-8 border-b border-vecto-line bg-vecto-surface px-2.5 py-0 text-meta font-medium text-vecto-ink-muted"
const TD = "h-row truncate border-b border-vecto-line px-2.5 py-0"
const NUM = "text-right tabular-nums"
const FT = "h-row border-t border-vecto-line-strong bg-vecto-surface px-2.5 py-0 font-semibold"
const COLUMNS = [
	{ label: __("Load Number"), width: "w-[13%]" },
	{ label: __("Lane"), width: "w-[27%]" },
	{ label: __("Delivered"), width: "w-[12%]" },
	{ label: __("Customer Rate"), width: "w-[12%]", right: true },
	{ label: __("Carrier Cost"), width: "w-[12%]", right: true },
	{ label: __("Margin"), width: "w-[12%]", right: true },
	{ label: __("Margin %"), width: "w-[12%]", right: true },
]

const summary = ref<LoadSummaryResult | null>(null)
const rows = ref<LoadRow[]>([])
const truncated = ref(false)
const loading = ref(false)
const error = ref<ApiError | null>(null)
const showChart = ref(false)

const money = (v: number | null | undefined, r: LoadRow) => formatMoney(v ?? 0, r.currency || props.currency)
const parts = (row: SummaryRow, key: "total_sell" | "total_buy" | "margin") =>
	formatMoneyParts(row.by_currency, key, props.currency)
const pct = (row: SummaryRow) =>
	row.by_currency.length > 1
		? row.by_currency.map((p) => formatPercent(p.margin_pct)).join(" · ")
		: formatPercent(row.margin_pct ?? 0)
// The chart compares margins in one currency; with several, it would compare unlike amounts.
const oneCurrency = computed(() => (summary.value?.total.by_currency.length ?? 0) <= 1)
const lane = (r: LoadRow) => `${r.origin_title || "—"} → ${r.destination_title || "—"}`

// Groups in the summary's order (largest sell first), each with its loaded rows.
const tableGroups = computed(() =>
	(summary.value?.groups ?? []).map((g) => ({
		...g,
		rows: rows.value.filter((r) => (r.shipper ?? null) === g.key),
	})),
)
const chartData = computed(() =>
	(summary.value?.groups ?? []).map((g) => ({
		customer: g.title || __("No Customer"),
		margin: g.margin ?? 0,
	})),
)

let run = 0
// quiet: a change elsewhere (brief 0031); the rows stay on screen, and a failure leaves them as they were.
async function load(quiet = false) {
	const mine = ++run
	if (!quiet) {
		loading.value = true
		error.value = null
	}
	const args = { ...props.searchArgs, costed: true }
	try {
		const [sum, first] = await Promise.all([
			get<LoadSummaryResult>("vecto.api.load.summary", { ...args, group_by: "shipper" }),
			get<SearchResult>("vecto.api.load.search", { ...args, group_by: "shipper", limit: PAGE }),
		])
		const all = [...first.items]
		let next = first.next_cursor
		while (next && all.length < MAX_ROWS) {
			const page = await get<SearchResult>("vecto.api.load.search", {
				...args,
				group_by: "shipper",
				limit: PAGE,
				cursor: next,
			})
			all.push(...page.items)
			next = page.next_cursor
		}
		if (mine !== run) return // a newer search started meanwhile
		summary.value = sum
		rows.value = all
		truncated.value = !!next
	} catch (e) {
		if (mine === run && !quiet)
			error.value =
				e instanceof ApiError ? e : new ApiError([{ code: "LOAD_FAILED", message: String(e) }])
	} finally {
		if (mine === run) loading.value = false
	}
}

function exportCsv() {
	const columns = [
		{ label: __("Customer"), value: (r: LoadRow) => r.shipper_title },
		{ label: __("Load Number"), value: (r: LoadRow) => r.load_number },
		{ label: __("Lane"), value: lane },
		{ label: __("Delivered"), value: (r: LoadRow) => r.delivery_date },
		{ label: __("Currency"), value: (r: LoadRow) => r.currency },
		{ label: __("Customer Rate"), value: (r: LoadRow) => r.total_sell },
		{ label: __("Carrier Cost"), value: (r: LoadRow) => r.total_buy },
		{ label: __("Margin"), value: (r: LoadRow) => r.margin },
		{ label: __("Margin %"), value: (r: LoadRow) => r.margin_pct },
	]
	const ordered = tableGroups.value.flatMap((g) => g.rows)
	downloadCsv(`margin-by-customer-${new Date().toISOString().slice(0, 10)}.csv`, toCsv(columns, ordered))
}

watch(
	() => JSON.stringify(props.searchArgs),
	() => load(),
	{ immediate: true },
)
defineExpose({ reload: load })
</script>
