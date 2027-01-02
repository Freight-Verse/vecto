<template>
	<!-- Reports (brief 0043 part 2, boards 96 to 99): margin, carrier scorecards, on-time and receivables aging for one
	     range and one currency. Every figure is the server's (vecto.api.report.*); the page draws and exports them. -->
	<div class="flex h-full min-h-0 flex-col" data-part="vecto.reports">
		<div
			role="toolbar"
			:aria-label="__('Report Toolbar')"
			class="flex min-h-10 shrink-0 flex-wrap items-center gap-2 border-b border-vecto-line bg-vecto-raised px-3 py-1.5"
		>
			<TabButtons
				v-model="pageTab"
				:options="tabOptions"
				:aria-label="__('Report')"
				data-part="vecto.reports.tabs"
			/>
			<span class="flex-1" />
			<template v-if="pageTab !== AI_TAB">
				<template v-if="period === 'custom'">
					<DatePicker
						v-model="dateFrom"
						:placeholder="__('From')"
						:aria-label="__('From')"
						class="w-32"
						data-part="vecto.reports.from"
					/>
					<DatePicker
						v-model="dateTo"
						:placeholder="__('To')"
						:aria-label="__('To')"
						class="w-32"
						data-part="vecto.reports.to"
					/>
				</template>
				<TabButtons
					v-model="period"
					:options="periodOptions"
					:aria-label="__('Date Range')"
					data-part="vecto.reports.range"
				/>
				<Select
					v-if="currencies.length > 1"
					v-model="pickedCurrency"
					:options="currencies.map((c) => ({ label: c, value: c }))"
					:aria-label="__('Currency')"
					class="w-24"
					data-part="vecto.reports.currency"
				/>
				<Button :disabled="!current" data-part="vecto.reports.export" @click="exportCsv">
					{{ __("Export") }}
				</Button>
			</template>
		</div>

		<AiSavedReports v-if="pageTab === AI_TAB" v-model:report="openReport" class="min-h-0 flex-1" />
		<div v-else class="min-h-0 flex-1 overflow-auto p-4" :aria-busy="loading">
			<p v-if="customIncomplete" class="text-meta text-vecto-ink-muted">
				{{ __("Pick a From and a To date, From first, to see the report.") }}
			</p>
			<EmptyState
				v-else-if="refused"
				:title="__('No Access')"
				:text="
					tab === 'aging'
						? __(
								'Receivables Aging is for TMS Finance. A TMS Admin or System Manager also needs ERPNext\'s Sales Invoice access, such as the Accounts User role.',
							)
						: __('Reports are for Account Managers, Dispatchers, TMS Finance and TMS Admins.')
				"
			/>
			<div v-else-if="error" data-part="vecto.reports.error">
				<ErrorState :error="error" />
				<div class="mt-3 flex justify-center">
					<Button :label="__('Retry')" data-part="vecto.reports.retry" @click="load()" />
				</div>
			</div>
			<template v-else-if="current">
				<p class="mb-3 text-meta text-vecto-ink-muted" data-part="vecto.reports.head">
					{{ headText(tab, current) }}
				</p>

				<!-- KPI tiles -->
				<div class="mb-3 grid grid-cols-2 gap-3 xl:grid-cols-4" data-part="vecto.reports.kpis">
					<div
						v-for="k in kpis"
						:key="k.label"
						class="rounded-4 border border-vecto-line bg-vecto-raised px-3 py-2.5"
					>
						<div class="text-label text-vecto-ink-muted">{{ k.label }}</div>
						<div class="text-xl font-semibold text-vecto-ink">{{ k.value }}</div>
						<div class="text-label text-vecto-ink-muted">{{ k.note }}</div>
					</div>
				</div>

				<!-- Margin (board 96) -->
				<div v-if="tab === 'margin'" class="grid gap-3 xl:grid-cols-2">
					<section
						class="rounded-4 border border-vecto-line bg-vecto-raised p-3"
						data-part="vecto.reports.margin.customers"
					>
						<h2 class="mb-2 font-semibold">{{ __("Margin by Customer") }}</h2>
						<p v-if="!margin.customers.length" class="text-meta text-vecto-ink-muted">
							{{ __("No delivered loads in this range.") }}
						</p>
						<BarList
							v-else
							:rows="
								margin.customers.map((c) => ({
									label: c.title,
									value: c.margin,
									text: formatAmount(c.margin, margin.currency),
								}))
							"
						/>
					</section>
					<section
						class="rounded-4 border border-vecto-line bg-vecto-raised"
						data-part="vecto.reports.margin.lanes"
					>
						<h2 class="px-3 pb-2 pt-3 font-semibold">{{ __("Top Lanes") }}</h2>
						<p v-if="!margin.lanes.length" class="px-3 pb-3 text-meta text-vecto-ink-muted">
							{{ __("No delivered loads in this range.") }}
						</p>
						<table v-else class="w-full text-shell">
							<thead class="bg-vecto-surface text-meta text-vecto-ink-muted">
								<tr>
									<th scope="col" class="px-2 py-1.5 text-left font-normal">
										{{ __("Lane") }}
									</th>
									<th scope="col" class="px-2 py-1.5 text-right font-normal">
										{{ __("Loads") }}
									</th>
									<th scope="col" class="px-2 py-1.5 text-right font-normal">
										{{ __("Revenue") }}
									</th>
									<th scope="col" class="px-2 py-1.5 text-right font-normal">
										{{ __("Margin") }}
									</th>
									<th scope="col" class="px-2 py-1.5 text-right font-normal">
										{{ __("Margin %") }}
									</th>
								</tr>
							</thead>
							<tbody>
								<tr
									v-for="(l, i) in margin.lanes"
									:key="i"
									class="border-t border-vecto-line"
								>
									<td class="px-2 py-1.5 font-medium">{{ laneText(l) }}</td>
									<td class="px-2 py-1.5 text-right tabular-nums">{{ l.loads }}</td>
									<td class="px-2 py-1.5 text-right tabular-nums">
										{{ formatAmount(l.revenue, margin.currency) }}
									</td>
									<td class="px-2 py-1.5 text-right tabular-nums">
										{{ formatAmount(l.margin, margin.currency) }}
									</td>
									<td class="px-2 py-1.5 text-right tabular-nums">
										{{ formatPercent(l.margin_pct) }}
									</td>
								</tr>
							</tbody>
						</table>
					</section>
				</div>

				<!-- Carrier Scorecards (board 97) -->
				<section
					v-else-if="tab === 'carriers'"
					class="rounded-4 border border-vecto-line bg-vecto-raised"
					data-part="vecto.reports.carriers.table"
				>
					<div class="flex items-baseline px-3 pb-2 pt-3">
						<h2 class="font-semibold">{{ __("Carrier Scorecards") }}</h2>
						<span class="flex-1" />
						<span class="text-label text-vecto-ink-muted">
							{{ __("Carriers with {0} or more loads in the range", [carriers.min_loads]) }}
						</span>
					</div>
					<p v-if="!carriers.carriers.length" class="px-3 pb-3 text-meta text-vecto-ink-muted">
						{{
							__("No carrier has {0} or more delivered loads in this range.", [
								carriers.min_loads,
							])
						}}
					</p>
					<table v-else class="w-full text-shell">
						<thead class="bg-vecto-surface text-meta text-vecto-ink-muted">
							<tr>
								<th scope="col" class="px-2 py-1.5 text-left font-normal">
									{{ __("Carrier") }}
								</th>
								<th scope="col" class="px-2 py-1.5 text-right font-normal">
									{{ __("Loads") }}
								</th>
								<th scope="col" class="px-2 py-1.5 text-right font-normal">
									{{ __("On-Time Pickup") }}
								</th>
								<th scope="col" class="px-2 py-1.5 text-right font-normal">
									{{ __("On-Time Delivery") }}
								</th>
								<th scope="col" class="px-2 py-1.5 text-right font-normal">
									{{ __("Tender Accept") }}
								</th>
								<th scope="col" class="px-2 py-1.5 text-right font-normal">
									{{ __("Check Calls") }}
								</th>
								<th scope="col" class="px-2 py-1.5 text-right font-normal">
									{{ __("Cost / Mile") }}
								</th>
								<th scope="col" class="px-2 py-1.5 text-left font-normal">
									{{ __("Overall") }}
								</th>
							</tr>
						</thead>
						<tbody>
							<tr
								v-for="c in carriers.carriers"
								:key="c.carrier"
								class="border-t border-vecto-line"
							>
								<td class="px-2 py-1.5 font-medium">
									<RouterLink
										:to="{ name: 'carrier', params: { carrierId: c.carrier } }"
										class="hover:underline focus-visible:underline"
									>
										{{ c.title }}
									</RouterLink>
								</td>
								<td class="px-2 py-1.5 text-right tabular-nums">{{ c.loads }}</td>
								<td
									class="px-2 py-1.5 text-right tabular-nums"
									:title="nText(c.on_time_pickup)"
								>
									{{ shareText(c.on_time_pickup) }}
								</td>
								<td
									class="px-2 py-1.5 text-right tabular-nums"
									:title="nText(c.on_time_delivery)"
								>
									{{ shareText(c.on_time_delivery) }}
								</td>
								<td
									class="px-2 py-1.5 text-right tabular-nums"
									:title="nText(c.tender_acceptance)"
								>
									{{ shareText(c.tender_acceptance) }}
								</td>
								<td class="px-2 py-1.5 text-right tabular-nums">
									{{ shareText(c.check_calls) }}
								</td>
								<td class="px-2 py-1.5 text-right tabular-nums">
									{{ formatAmount(c.cost_per_mile, carriers.currency) }}
								</td>
								<td class="px-2 py-1.5">
									<ToneBadge
										v-if="c.grade"
										:label="gradeLabel(c.grade)"
										:tone="GRADE_TONE[c.grade]"
									/>
									<span v-else class="text-vecto-ink-muted">—</span>
								</td>
							</tr>
						</tbody>
					</table>
				</section>

				<!-- On-Time (board 98) -->
				<div v-else-if="tab === 'on_time'" class="grid gap-3 xl:grid-cols-[3fr_2fr]">
					<section
						class="rounded-4 border border-vecto-line bg-vecto-raised p-3"
						data-part="vecto.reports.on_time.series"
					>
						<div class="mb-2 flex items-center">
							<h2 class="font-semibold">
								{{
									onTime.by === "week"
										? __("On-Time Delivery by Week")
										: __("On-Time Delivery by Month")
								}}
							</h2>
							<span class="flex-1" />
							<TabButtons
								v-model="seriesView"
								:options="viewOptions"
								:aria-label="__('Show As')"
							/>
						</div>
						<p v-if="!hasMeasured(onTime.series)" class="text-meta text-vecto-ink-muted">
							{{ __("No deliveries with an arrival time in this range.") }}
						</p>
						<div v-else-if="seriesView === 'chart'" class="h-56">
							<BarChart
								:data="seriesData"
								x="label"
								:y="['pct']"
								:y-axis="{ format: (v: number) => `${v}%` }"
								:series-config="{ pct: { label: __('On-Time Delivery') } }"
							/>
						</div>
						<table v-else class="w-full text-shell">
							<thead class="text-vecto-ink-muted">
								<tr>
									<th scope="col" class="py-1 text-left font-normal">
										{{
											onTime.by === "week" ? __("Week Starting") : __("Month Starting")
										}}
									</th>
									<th scope="col" class="py-1 text-right font-normal">
										{{ __("On-Time Delivery") }}
									</th>
									<th scope="col" class="py-1 text-right font-normal">
										{{ __("Deliveries") }}
									</th>
								</tr>
							</thead>
							<tbody>
								<tr
									v-for="s in onTime.series"
									:key="s.start"
									class="border-t border-vecto-line"
								>
									<td class="py-1">{{ formatDate(s.start) }}</td>
									<td class="py-1 text-right tabular-nums">{{ formatPercent(s.pct) }}</td>
									<td class="py-1 text-right tabular-nums">{{ s.n }}</td>
								</tr>
							</tbody>
						</table>
					</section>
					<section
						class="rounded-4 border border-vecto-line bg-vecto-raised p-3"
						data-part="vecto.reports.on_time.causes"
					>
						<h2 class="mb-2 font-semibold">{{ __("Late Deliveries by Cause") }}</h2>
						<p v-if="!onTime.causes.length" class="text-meta text-vecto-ink-muted">
							{{ __("No late deliveries in this range.") }}
						</p>
						<BarList
							v-else
							:rows="
								onTime.causes.map((c) => ({
									label: causeLabel(c.category),
									value: c.count,
									text: String(c.count),
								}))
							"
						/>
						<p class="mt-3 text-label text-vecto-ink-muted">
							{{
								__("Causes come from the reason picked when a load's exception was resolved.")
							}}
						</p>
					</section>
				</div>

				<!-- Receivables Aging (board 99) -->
				<div v-else class="grid gap-3 xl:grid-cols-[2fr_3fr]">
					<section
						class="rounded-4 border border-vecto-line bg-vecto-raised p-3"
						data-part="vecto.reports.aging.buckets"
					>
						<h2 class="mb-2 font-semibold">{{ __("Open Receivables by Age") }}</h2>
						<BarList
							:rows="
								aging.buckets.map((b) => ({
									label: bucketLabel(b.bucket),
									value: b.amount,
									text: formatAmount(b.amount, aging.currency),
								}))
							"
						/>
						<p class="mt-3 text-label text-vecto-ink-muted">
							{{ __("From ERPNext's open Sales Invoices, by due date.") }}
						</p>
					</section>
					<section
						class="rounded-4 border border-vecto-line bg-vecto-raised"
						data-part="vecto.reports.aging.customers"
					>
						<h2 class="px-3 pb-2 pt-3 font-semibold">{{ __("By Customer") }}</h2>
						<p v-if="!aging.customers.length" class="px-3 pb-3 text-meta text-vecto-ink-muted">
							{{ __("No open receivables.") }}
						</p>
						<table v-else class="w-full text-shell">
							<thead class="bg-vecto-surface text-meta text-vecto-ink-muted">
								<tr>
									<th scope="col" class="px-2 py-1.5 text-left font-normal">
										{{ __("Customer") }}
									</th>
									<th scope="col" class="px-2 py-1.5 text-right font-normal">
										{{ __("Current") }}
									</th>
									<th scope="col" class="px-2 py-1.5 text-right font-normal">
										{{ __("1–30") }}
									</th>
									<th scope="col" class="px-2 py-1.5 text-right font-normal">
										{{ __("31–60") }}
									</th>
									<th scope="col" class="px-2 py-1.5 text-right font-normal">
										{{ __("61+") }}
									</th>
									<th scope="col" class="px-2 py-1.5 text-right font-normal">
										{{ __("Total") }}
									</th>
								</tr>
							</thead>
							<tbody>
								<tr
									v-for="(c, i) in aging.customers"
									:key="c.customer || `others-${i}`"
									class="border-t border-vecto-line"
								>
									<td class="px-2 py-1.5 font-medium">{{ c.title }}</td>
									<td class="px-2 py-1.5 text-right tabular-nums">
										{{ moneyOrDash(c.current, aging.currency) }}
									</td>
									<td class="px-2 py-1.5 text-right tabular-nums">
										{{ moneyOrDash(c["1_30"], aging.currency) }}
									</td>
									<td class="px-2 py-1.5 text-right tabular-nums">
										{{ moneyOrDash(c["31_60"], aging.currency) }}
									</td>
									<td
										class="px-2 py-1.5 text-right tabular-nums"
										:class="c.over_60 ? 'text-vecto-danger-ink' : ''"
									>
										{{ moneyOrDash(c.over_60, aging.currency) }}
									</td>
									<td class="px-2 py-1.5 text-right font-medium tabular-nums">
										{{ formatAmount(c.total, aging.currency) }}
									</td>
								</tr>
							</tbody>
						</table>
					</section>
				</div>
			</template>
			<div v-else class="space-y-3" :aria-label="__('Loading')">
				<div class="grid grid-cols-2 gap-3 xl:grid-cols-4">
					<div
						v-for="i in 4"
						:key="i"
						class="h-[70px] animate-pulse rounded-4 bg-vecto-line motion-reduce:animate-none"
					/>
				</div>
				<div class="h-56 animate-pulse rounded-4 bg-vecto-line motion-reduce:animate-none" />
			</div>
		</div>
	</div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { useRoute, useRouter } from "vue-router"
import { Button, DatePicker, Select, TabButtons } from "frappe-ui"
import { BarChart } from "frappe-ui/charts"
import AiSavedReports from "@/components/reports/AiSavedReports.vue"
import BarList from "@/components/reports/BarList.vue"
import EmptyState from "@/components/EmptyState.vue"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import { ApiError, get } from "@/api"
import { downloadCsv } from "@/list/csv"
import { formatAmount, formatDate, formatPercent } from "@/list/format"
import {
	AI_TAB,
	GRADE_TONE,
	METHODS,
	PERIODS,
	REPORT_TABS,
	bucketLabel,
	causeLabel,
	csvFor,
	currencyOptions,
	delayText,
	gradeLabel,
	headText,
	laneText,
	moneyOrDash,
	currentReport,
	exportFileName,
	hasMeasured,
	picksFromQuery,
	refreshGate,
	watchedDoctypes,
	reportKey,
	periodLabel,
	reportArgs,
	seriesLabel,
	shareText,
	tabLabel,
	type AgingReport,
	type AnyReport,
	type CarriersReport,
	type MarginReport,
	type OnTimeReport,
	type PageTab,
	type Period,
	type ReportTab,
	type Share,
} from "@/modules/reports"
import { SEARCH as AI_SEARCH, type SavedReportList } from "@/modules/aiReports"
import { useLive } from "@/realtime"
import { __ } from "@/translate"

const route = useRoute()
const router = useRouter()

const picked = picksFromQuery(route.query)
const tab = ref<ReportTab>(picked.tab)
// The tab on screen: one of the four reports (`tab`), or From Vecto AI with the saved report it has open.
const pageTab = ref<PageTab>(picked.ai ? AI_TAB : picked.tab)
const openReport = ref<string | null>(picked.report ?? null)
watch(pageTab, (t) => {
	if (t !== AI_TAB) tab.value = t
})
const period = ref<Period>(picked.period)
const dateFrom = ref<string | undefined>(picked.from)
const dateTo = ref<string | undefined>(picked.to)
const currency = ref<string | null>(picked.currency)
const seriesView = ref<"chart" | "table">("chart")

// From Vecto AI shows for someone who can save a report or open one (or who has a link to one).
const aiShown = ref(picked.ai)
function checkAiTab() {
	get<SavedReportList>(AI_SEARCH, { limit: 1 })
		.then((list) => {
			if (list.can_save || list.items.length) aiShown.value = true
		})
		.catch(() => {}) // the four reports still work
}
checkAiTab()
// A report shared with them while the page is open: the tab appears without a reload.
useLive(
	() => checkAiTab(),
	() => (aiShown.value ? null : { doctypes: ["Vecto AI Saved Report"] }),
)
const tabOptions = computed(() => [
	...REPORT_TABS.map((t) => ({ label: tabLabel(t), value: t })),
	...(aiShown.value ? [{ label: __("From Vecto AI"), value: AI_TAB }] : []),
])
const periodOptions = PERIODS.map((p) => ({ label: periodLabel(p), value: p }))
const viewOptions = [
	{ label: __("Chart"), value: "chart" },
	{ label: __("Table"), value: "table" },
]

const report = ref<AnyReport | null>(null)
const shown = ref<ReportTab | null>(null) // the tab `report` belongs to
const shownKey = ref<string | null>(null) // the tab and arguments `report` answers
const error = ref<ApiError | null>(null)
const refused = ref(false)
const loading = ref(false)
let ticket = 0 // an answer for an older tab, range or currency is dropped
const gate = refreshGate()

const args = computed(() => reportArgs(period.value, dateFrom.value, dateTo.value, currency.value))
const wantedKey = computed(() => reportKey(tab.value, args.value))
// The report on screen answers what is picked now: after a change the old one is neither shown nor exported.
const current = computed(() => currentReport(report.value, shownKey.value, wantedKey.value))
const customIncomplete = computed(() => args.value === null)
const currencies = computed(() => currencyOptions(report.value))
// The picker shows the currency the report used (the company's by default) without storing it, so the first answer
// doesn't fetch again.
const pickedCurrency = computed({
	get: () => currency.value ?? report.value?.currency ?? undefined,
	set: (value: string | undefined) => {
		currency.value = value || null
	},
})

const margin = computed(() => report.value as MarginReport)
const carriers = computed(() => report.value as CarriersReport)
const onTime = computed(() => report.value as OnTimeReport)
const aging = computed(() => report.value as AgingReport)
const seriesData = computed(() =>
	// A period with no measured delivery stays empty (null), not 0%: no bar, and the table shows a dash.
	onTime.value.series.map((s) => ({ label: seriesLabel(s.start, onTime.value.by), pct: s.pct })),
)

function nText(share: Share): string {
	return __("n = {0}", [share.n])
}

async function load() {
	if (pageTab.value === AI_TAB) return // From Vecto AI loads its own list
	if (!gate.start(wantedKey.value)) return
	const mine = ++ticket
	const wanted = args.value
	if (!wanted) {
		gate.finish()
		loading.value = false
		return
	}
	const which = tab.value
	loading.value = true
	error.value = null
	refused.value = false
	try {
		const got = await get<AnyReport>(METHODS[which], wanted)
		if (mine !== ticket) return
		report.value = got
		shown.value = which
		shownKey.value = reportKey(which, wanted)
	} catch (e) {
		if (mine !== ticket) return
		report.value = null
		shown.value = null
		shownKey.value = null
		if (e instanceof ApiError && e.status === 403) refused.value = true
		else error.value = e instanceof ApiError ? e : new ApiError([{ code: "ERROR", message: String(e) }])
	} finally {
		if (mine === ticket) {
			loading.value = false
			if (gate.finish()) load()
		}
	}
}

// Moving to another report's URL while the page is open (a link, Back) shows that report.
watch(
	() => route.query,
	(query) => {
		const p = picksFromQuery(query)
		const page: PageTab = p.ai ? AI_TAB : p.tab
		if (page !== pageTab.value) pageTab.value = page
		if ((p.report ?? null) !== openReport.value) openReport.value = p.report ?? null
		// From Vecto AI's URL carries no range or currency: the four reports keep theirs for when the person goes back.
		if (p.ai) return
		if (p.tab !== tab.value) tab.value = p.tab
		if (p.period !== period.value) period.value = p.period
		if (p.period === "custom") {
			if (p.from !== dateFrom.value) dateFrom.value = p.from
			if (p.to !== dateTo.value) dateTo.value = p.to
		}
		if (p.currency !== currency.value) currency.value = p.currency
	},
)

watch(
	[tab, pageTab, openReport, period, dateFrom, dateTo, currency],
	() => {
		if (pageTab.value === AI_TAB) {
			router.replace({
				query: openReport.value ? { tab: AI_TAB, report: openReport.value } : { tab: AI_TAB },
			})
			return
		}
		const query: Record<string, string> = { tab: tab.value, period: period.value }
		if (period.value === "custom") {
			if (dateFrom.value) query.from = dateFrom.value
			if (dateTo.value) query.to = dateTo.value
		}
		if (currency.value) query.currency = currency.value
		router.replace({ query })
		load()
	},
	{ immediate: true },
)

const kpis = computed(() => {
	const r = report.value
	if (!r) return []
	const days = __("{0} to {1}", [formatDate(r.range.from), formatDate(r.range.to)])
	if (shown.value === "margin") {
		const k = (r as MarginReport).kpis
		return [
			{ label: __("Revenue"), value: formatAmount(k.revenue, r.currency), note: __("delivered loads") },
			{
				label: __("Margin"),
				value: formatAmount(k.margin, r.currency),
				note: __("{0} of revenue", [formatPercent(k.margin_pct)]),
			},
			{ label: __("Loads"), value: String(k.loads), note: __("delivered · cancelled excluded") },
			{ label: __("Margin per Load"), value: formatAmount(k.margin_per_load, r.currency), note: days },
		]
	}
	if (shown.value === "carriers") {
		const k = (r as CarriersReport).kpis
		return [
			{ label: __("Carriers Used"), value: String(k.carriers_used), note: days },
			{
				label: __("On-Time Delivery"),
				value: shareText(k.on_time_delivery),
				note: __("n = {0} loads with a delivery time", [k.on_time_delivery.n]),
			},
			{
				label: __("Tender Acceptance"),
				value: shareText(k.tender_acceptance),
				note: __("n = {0} offers answered in the range, by answer date", [k.tender_acceptance.n]),
			},
		]
	}
	if (shown.value === "on_time") {
		const o = r as OnTimeReport
		return [
			{
				label: __("On-Time Pickup"),
				value: shareText(o.kpis.on_time_pickup),
				note: __("within {0} min of window · n = {1}", [o.grace_minutes, o.kpis.on_time_pickup.n]),
			},
			{
				label: __("On-Time Delivery"),
				value: shareText(o.kpis.on_time_delivery),
				note: __("n = {0}", [o.kpis.on_time_delivery.n]),
			},
			{ label: __("Late Loads"), value: String(o.kpis.late_loads), note: days },
			{
				label: __("Average Delay"),
				value: delayText(o.kpis.average_delay_minutes),
				note: __("late stops only"),
			},
		]
	}
	const a = r as AgingReport
	return [
		{
			label: __("Open Receivables"),
			value: formatAmount(a.kpis.open, r.currency),
			note: __("as of today"),
		},
		{
			label: __("Overdue"),
			value: formatAmount(a.kpis.overdue, r.currency),
			note:
				a.kpis.overdue_pct === null
					? __("of open")
					: __("{0} of open", [formatPercent(a.kpis.overdue_pct)]),
		},
		{
			label: __("Days to Pay"),
			value: a.kpis.days_to_pay === null ? "—" : String(a.kpis.days_to_pay),
			note: __("average, invoices paid in the range"),
		},
		{
			label: __("Over 60 Days"),
			value: formatAmount(a.kpis.over_60, r.currency),
			note: __("{0} invoices", [a.kpis.over_60_invoices]),
		},
	]
})

// Refresh when what the shown report reads changes: loads and tenders, or ERPNext's invoices and payments.
useLive(
	() => load(),
	() => ({ doctypes: watchedDoctypes(tab.value) }),
)

function exportCsv() {
	const r = current.value
	if (!r || !shown.value) return
	const { name, csv } = csvFor(shown.value, r)
	downloadCsv(exportFileName(shown.value, r, name), csv)
}
</script>
