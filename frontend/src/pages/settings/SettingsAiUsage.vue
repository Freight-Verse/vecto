<template>
	<!-- Settings · AI Usage (brief 0050 part 3, board 134): everyone's Vecto AI tokens for TMS Admins, by period and
	     key: tiles, tokens per day, by model and by person. Own-key tokens show as one total per person: a person's
	     provider and models stay theirs. Read only. -->
	<SettingsFrame page="settings-ai-usage" part="vecto.settings.ai_usage" :title="__('AI Usage')">
		<template #actions>
			<Button :disabled="!data" data-part="vecto.settings.ai_usage.export" @click="exportCsv">
				{{ __("Export") }}
			</Button>
		</template>
		<div class="flex flex-wrap items-center gap-2" data-part="vecto.settings.ai_usage.filters">
			<Select
				v-model="period"
				:options="PERIODS"
				:aria-label="__('Period')"
				class="w-36"
				data-part="vecto.settings.ai_usage.period"
			/>
			<TabButtons
				v-model="keys"
				:options="KEY_FILTERS"
				:aria-label="__('Keys')"
				data-part="vecto.settings.ai_usage.keys"
			/>
		</div>
		<div v-if="loading && !data" class="space-y-3" aria-busy="true" :aria-label="__('Loading')">
			<div class="grid grid-cols-2 gap-3 xl:grid-cols-4">
				<div
					v-for="i in 4"
					:key="i"
					class="h-[70px] animate-pulse rounded-4 bg-vecto-line motion-reduce:animate-none"
				/>
			</div>
			<div class="h-40 animate-pulse rounded-4 bg-vecto-line motion-reduce:animate-none" />
		</div>
		<ErrorState v-else-if="error && !data" :error="error" @retry="load" />
		<template v-else-if="data">
			<div class="grid grid-cols-2 gap-3 xl:grid-cols-4" data-part="vecto.settings.ai_usage.tiles">
				<div v-for="t in tiles" :key="t.label" :class="TILE">
					<div class="text-label text-vecto-ink-muted">{{ t.label }}</div>
					<div class="text-xl font-semibold text-vecto-ink">{{ t.value }}</div>
					<div class="text-label text-vecto-ink-muted">{{ t.note }}</div>
				</div>
			</div>
			<EmptyState
				v-if="!data.tiles.answers"
				:title="__('No AI Use Yet')"
				:description="__('Nobody has chatted with Vecto AI in this period.')"
			/>
			<template v-else>
				<section :class="BOX" data-part="vecto.settings.ai_usage.per_day">
					<h2 class="mb-2 font-semibold">{{ __("Tokens per Day") }}</h2>
					<DayBars :days="data.per_day" />
				</section>
				<div class="grid gap-3 xl:grid-cols-2">
					<section :class="BOX" data-part="vecto.settings.ai_usage.by_model">
						<h2 class="mb-2 font-semibold">{{ __("By Model") }}</h2>
						<table class="w-full border-collapse">
							<thead>
								<tr>
									<th v-for="h in MODEL_HEADS" :key="h" scope="col" :class="TH">{{ h }}</th>
								</tr>
							</thead>
							<tbody>
								<tr v-for="(m, i) in data.by_model" :key="modelRowKey(m, i)" :class="ROW">
									<td :class="[TD, 'font-medium']">{{ m.title }}</td>
									<td :class="TD">
										<ToneBadge
											:tone="m.key_kind === 'Personal' ? 'info' : 'neutral'"
											:label="
												m.key_kind === 'Personal' ? __('Personal') : __('Company')
											"
										/>
									</td>
									<td :class="[TD, 'tabular-nums']">{{ tokens(m.tokens) }}</td>
									<td :class="[TD, 'tabular-nums']">{{ m.answers }}</td>
									<td :class="TD">
										<span class="flex items-center gap-2">
											<span class="h-2 w-20 rounded-1 bg-vecto-line" aria-hidden="true">
												<span
													class="block h-full rounded-1 bg-vecto-info"
													:style="{ width: `${m.share}%` }"
												/>
											</span>
											<span class="tabular-nums">{{ m.share }}%</span>
										</span>
									</td>
								</tr>
							</tbody>
						</table>
					</section>
					<section :class="BOX" data-part="vecto.settings.ai_usage.by_person">
						<h2 class="mb-2 font-semibold">{{ __("By Person") }}</h2>
						<table class="w-full border-collapse">
							<thead>
								<tr>
									<th v-for="h in PERSON_HEADS" :key="h" scope="col" :class="TH">
										{{ h }}
									</th>
								</tr>
							</thead>
							<tbody>
								<tr v-for="p in data.by_person" :key="p.user ?? 'others'" :class="ROW">
									<td :class="[TD, 'font-medium']">{{ p.full_name }}</td>
									<td :class="TD">{{ p.role ?? "" }}</td>
									<td :class="[TD, 'tabular-nums']">{{ tokens(p.company_tokens) }}</td>
									<td :class="[TD, 'tabular-nums']">
										{{ p.own_tokens ? tokens(p.own_tokens) : "—" }}
									</td>
									<td :class="TD">{{ p.most_used ?? "" }}</td>
								</tr>
							</tbody>
						</table>
					</section>
				</div>
			</template>
			<p class="text-meta text-vecto-ink-muted">
				{{
					__(
						"Counts are Vecto AI chat answers in the site's time zone. Own-key tokens are billed to each person; their models aren't shown here.",
					)
				}}
			</p>
		</template>
	</SettingsFrame>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue"
import { Button, Select, TabButtons } from "frappe-ui"
import EmptyState from "@/components/EmptyState.vue"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import DayBars from "@/components/settings/DayBars.vue"
import SettingsFrame from "@/components/settings/SettingsFrame.vue"
import { get, type ApiError } from "@/api"
import { downloadCsv } from "@/list/csv"
import {
	KEY_FILTERS,
	PERIODS,
	tokens,
	usageCsv,
	type UsageKeys,
	type UsagePeriod,
	type UsageSummary,
	modelRowKey,
} from "@/modules/aiUsage"
import { ROW, TD, TH } from "@/settings"
import { __ } from "@/translate"

const BOX = "rounded-4 border border-vecto-line px-3.5 py-3"
const TILE = "rounded-4 border border-vecto-line bg-vecto-raised px-3 py-2.5"
const MODEL_HEADS = [__("Model"), __("Key"), __("Tokens"), __("Answers"), __("Share")]
const PERSON_HEADS = [__("Person"), __("Role"), __("Company Keys"), __("Own Key"), __("Most Used")]

const period = ref<UsagePeriod>("last_30_days")
const keys = ref<UsageKeys>("all")
const data = ref<UsageSummary | null>(null)
const loading = ref(false)
const error = ref<ApiError | null>(null)
let ticket = 0

const tiles = computed(() => {
	const t = data.value?.tiles
	if (!t) return []
	const share = t.tokens ? Math.round((t.personal_tokens * 100) / t.tokens) : 0
	return [
		{
			label: __("Tokens"),
			value: tokens(t.tokens),
			note: PERIODS.find((p) => p.value === data.value?.period)?.label ?? "",
		},
		{ label: __("Answers"), value: String(t.answers), note: __("Vecto AI chat") },
		{
			label: __("People Using Vecto AI"),
			value: __("{0} of {1}", [t.people, t.people_total ?? t.people]),
			note: __("{0} with their own key", [t.people_own_key]),
		},
		{
			label: __("Personal-Key Tokens"),
			value: tokens(t.personal_tokens),
			note: __("{0}% of all · billed to them", [share]),
		},
	]
})

async function load() {
	const mine = ++ticket
	loading.value = true
	error.value = null
	try {
		const out = await get<UsageSummary>("vecto.api.ai_usage.summary", {
			period: period.value,
			keys: keys.value,
			everyone: 1,
		})
		if (mine === ticket) data.value = out // a reply for a filter no longer shown is dropped
	} catch (e) {
		if (mine === ticket) error.value = e as ApiError
	} finally {
		if (mine === ticket) loading.value = false
	}
}

function exportCsv() {
	if (!data.value) return
	downloadCsv(`ai-usage-${data.value.period}-${data.value.keys}.csv`, usageCsv(data.value))
}

watch([period, keys], () => {
	data.value = null // never show the last filter's numbers under the new one
	load()
})
onMounted(load)
defineExpose({ load })
</script>
