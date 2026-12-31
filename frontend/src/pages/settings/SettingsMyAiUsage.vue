<template>
	<!-- Settings · My AI Usage (brief 0050 part 3, board 133): the person's own Vecto AI use, this month unless they
	     pick another period or key, with the same filters as Settings · AI Usage. Today's company tokens against the
	     daily limit, company and own-key tokens, changes confirmed from chat previews, tokens per day, by model, and
	     their largest chats. Only their own. Read only. -->
	<SettingsFrame page="settings-my-ai-usage" part="vecto.settings.my_ai_usage" :title="__('My AI Usage')">
		<div class="flex flex-wrap items-center gap-2" data-part="vecto.settings.my_ai_usage.filters">
			<Select
				v-model="period"
				:options="PERIODS"
				:aria-label="__('Period')"
				class="w-36"
				data-part="vecto.settings.my_ai_usage.period"
			/>
			<TabButtons
				v-model="keys"
				:options="KEY_FILTERS"
				:aria-label="__('Keys')"
				data-part="vecto.settings.my_ai_usage.keys"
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
		<template v-else-if="data && me">
			<div class="grid grid-cols-2 gap-3 xl:grid-cols-4" data-part="vecto.settings.my_ai_usage.tiles">
				<div :class="TILE" data-part="vecto.settings.my_ai_usage.today">
					<div class="text-label text-vecto-ink-muted">{{ __("Today · Company Tokens") }}</div>
					<div class="text-xl font-semibold text-vecto-ink">
						{{ tokens(me.company_tokens_today) }}
					</div>
					<div
						class="my-1 h-1.5 rounded-1 bg-vecto-line"
						role="progressbar"
						:aria-label="__('Daily limit used')"
						:aria-valuenow="used"
						aria-valuemin="0"
						aria-valuemax="100"
					>
						<span
							class="block h-full rounded-1"
							:class="used >= 100 ? 'bg-vecto-warning' : 'bg-vecto-info'"
							:style="{ width: `${used}%` }"
						/>
					</div>
					<div class="text-label text-vecto-ink-muted">
						{{ __("of your {0} daily limit", [tokens(me.daily_limit)]) }}
					</div>
				</div>
				<div v-for="t in tiles" :key="t.label" :class="TILE">
					<div class="text-label text-vecto-ink-muted">{{ t.label }}</div>
					<div class="text-xl font-semibold text-vecto-ink">{{ t.value }}</div>
					<div class="text-label text-vecto-ink-muted">{{ t.note }}</div>
				</div>
			</div>
			<EmptyState
				v-if="!data.tiles.answers"
				:title="__('No AI Use in This Period')"
				:description="__('Your Vecto AI chats show here.')"
			/>
			<template v-else>
				<section :class="BOX" data-part="vecto.settings.my_ai_usage.per_day">
					<h2 class="mb-2 font-semibold">{{ __("Your Tokens per Day") }}</h2>
					<DayBars :days="data.per_day" />
				</section>
				<div class="grid gap-3 xl:grid-cols-2">
					<section :class="BOX" data-part="vecto.settings.my_ai_usage.by_model">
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
												m.key_kind === 'Personal' ? __('Your Key') : __('Company')
											"
										/>
									</td>
									<td :class="[TD, 'tabular-nums']">{{ tokens(m.tokens) }}</td>
									<td :class="[TD, 'tabular-nums']">{{ m.answers }}</td>
								</tr>
							</tbody>
						</table>
					</section>
					<section :class="BOX" data-part="vecto.settings.my_ai_usage.largest">
						<h2 class="mb-2 font-semibold">
							{{ __("Largest Conversations · {0}", [periodLabel]) }}
						</h2>
						<table class="w-full border-collapse">
							<thead>
								<tr>
									<th v-for="h in CHAT_HEADS" :key="h" scope="col" :class="TH">{{ h }}</th>
								</tr>
							</thead>
							<tbody>
								<tr
									v-for="(c, i) in me.largest_conversations"
									:key="c.conversation ?? i"
									:class="ROW"
								>
									<td :class="[TD, 'font-medium']">
										<button
											v-if="c.conversation"
											type="button"
											class="text-left hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
											@click="openChat(c.conversation)"
										>
											{{ c.title }}
										</button>
										<span v-else class="text-vecto-ink-muted">{{ c.title }}</span>
									</td>
									<td :class="TD">
										{{ c.own ? __("{0} · your key", [c.model]) : c.model }}
									</td>
									<td :class="[TD, 'tabular-nums']">{{ tokens(c.tokens) }}</td>
								</tr>
							</tbody>
						</table>
					</section>
				</div>
			</template>
			<p class="text-meta text-vecto-ink-muted">
				{{
					__(
						"Company tokens count against your daily limit, which resets at midnight. Your own key's tokens are billed to you and don't count.",
					)
				}}
			</p>
		</template>
	</SettingsFrame>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue"
import { useRouter } from "vue-router"
import { Select, TabButtons } from "frappe-ui"
import EmptyState from "@/components/EmptyState.vue"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import DayBars from "@/components/settings/DayBars.vue"
import SettingsFrame from "@/components/settings/SettingsFrame.vue"
import { get, type ApiError } from "@/api"
import {
	KEY_FILTERS,
	PERIODS,
	limitShare,
	tokens,
	type UsageKeys,
	type UsagePeriod,
	type UsageSummary,
	modelRowKey,
} from "@/modules/aiUsage"
import { ROW, TD, TH } from "@/settings"
import { useChat } from "@/stores/chat"
import { __ } from "@/translate"

const BOX = "rounded-4 border border-vecto-line px-3.5 py-3"
const TILE = "rounded-4 border border-vecto-line bg-vecto-raised px-3 py-2.5"
const MODEL_HEADS = [__("Model"), __("Key"), __("Tokens"), __("Answers")]
const CHAT_HEADS = [__("Conversation"), __("Model"), __("Tokens")]

const chat = useChat()
const router = useRouter()
const period = ref<UsagePeriod>("this_month") // board 133's default
const keys = ref<UsageKeys>("all")
const data = ref<UsageSummary | null>(null)
const loading = ref(false)
const error = ref<ApiError | null>(null)
let ticket = 0
// The period the numbers on screen are for (the reply's), for the tile labels.
const periodLabel = computed(() => PERIODS.find((p) => p.value === data.value?.period)?.label ?? "")

const me = computed(() => data.value?.me ?? null)
const used = computed(() => (me.value ? limitShare(me.value.company_tokens_today, me.value.daily_limit) : 0))
const tiles = computed(() => {
	const d = data.value
	if (!d || !d.me) return []
	const company = d.by_model.filter((m) => m.key_kind === "Company")
	const own = d.by_model.filter((m) => m.key_kind === "Personal")
	const sum = (rows: typeof company) => rows.reduce((n, m) => n + m.tokens, 0)
	// A key the filter leaves out has no tile: its usage isn't in this reply, and 0 would read as none used.
	const shown = d.keys ?? "all"
	return [
		shown !== "personal" && {
			label: __("{0} · Company Keys", [periodLabel.value]),
			value: tokens(sum(company)),
			note: __("{0} answers", [d.me.company_answers]),
		},
		shown !== "company" && {
			label: __("{0} · Your Key", [periodLabel.value]),
			value: tokens(sum(own)),
			note: own.length ? __("billed to you") : __("no own key used"),
		},
		{
			label: __("Changes Confirmed"),
			value: String(d.me.changes_confirmed),
			note: __("from {0} previews", [d.me.previews]),
		},
	].filter((t) => !!t)
})

/** Opens the chat on the Vecto AI page (the page shows the chat the panel has open). */
function openChat(name: string) {
	void chat.open(name)
	void router.push({ name: "ai" })
}

async function load() {
	const mine = ++ticket
	loading.value = true
	error.value = null
	try {
		const out = await get<UsageSummary>("vecto.api.ai_usage.summary", {
			period: period.value,
			keys: keys.value,
		})
		if (mine === ticket) data.value = out // a reply for a filter no longer shown is dropped
	} catch (e) {
		if (mine === ticket) error.value = e as ApiError
	} finally {
		if (mine === ticket) loading.value = false
	}
}

watch([period, keys], () => {
	data.value = null // never show the last filter's numbers under the new one
	load()
})
onMounted(load)
defineExpose({ load })
</script>
