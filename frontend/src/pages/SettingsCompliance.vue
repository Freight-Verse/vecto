<template>
	<!-- Settings · Carrier Compliance (brief 0029 part 2, canvas boards 168-175): the regions, one region's settings
	     with a preview before saving, the write-only web key, the last re-check run with Run Now, and the carriers
	     affected now. Carrier Managers see it read-only (board 175). -->
	<div class="flex h-full min-h-0 text-shell" data-part="vecto.settings.compliance">
		<nav
			:aria-label="__('Settings')"
			class="w-48 shrink-0 border-r border-vecto-line px-2 py-3"
			data-part="vecto.settings.nav"
		>
			<div class="px-2 pb-1 text-label font-medium text-vecto-ink-muted">{{ __("Carriers") }}</div>
			<RouterLink
				to="/settings/compliance"
				aria-current="page"
				class="flex h-row items-center rounded-3 bg-vecto-hover px-2 font-medium"
			>
				{{ __("Carrier Compliance") }}
			</RouterLink>
		</nav>

		<div class="min-w-0 flex-1 overflow-auto bg-vecto-paper">
			<div class="flex max-w-[1180px] flex-col gap-3 px-4 py-3.5">
				<div class="flex flex-wrap items-baseline gap-2.5">
					<h1 class="text-[16px] font-semibold">{{ __("Carrier Compliance") }}</h1>
					<span class="text-vecto-ink-muted">
						{{
							__(
								"One region per regulator. Each region checks its carriers against its own registry.",
							)
						}}
					</span>
					<span class="flex-1" />
					<!-- Default Region (board 190): its policy judges carriers with no USDOT or MC. -->
					<span
						v-if="overview?.regions.length"
						class="flex items-center gap-2 self-center"
						data-part="vecto.settings.compliance.default-region"
					>
						<Tooltip :text="DEFAULT_HELP">
							<span
								tabindex="0"
								class="cursor-help rounded-2 text-meta text-vecto-ink-muted underline decoration-dotted underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
							>
								{{ __("Default Region") }}
							</span>
						</Tooltip>
						<Dropdown
							v-if="overview.region?.can_edit"
							:options="defaultOptions"
							placement="right"
						>
							<Button :label="defaultTitle" icon-right="lucide-chevron-down" />
						</Dropdown>
						<span v-else class="font-medium">{{ defaultTitle }}</span>
					</span>
				</div>

				<div v-if="loading && !overview" class="grid grid-cols-3 gap-2.5" aria-busy="true">
					<div v-for="i in 3" :key="i" class="h-16 animate-pulse rounded-4 bg-vecto-line" />
				</div>
				<ErrorState v-else-if="error && !overview" :error="error" />
				<EmptyState
					v-else-if="overview && !overview.regions.length"
					:title="__('No Compliance Regions')"
					:description="
						__('A region is added with its registry adapter. FMCSA for the US comes with Vecto.')
					"
				/>

				<template v-else-if="overview">
					<div
						class="grid grid-cols-[repeat(auto-fill,minmax(240px,1fr))] gap-2.5"
						role="group"
						:aria-label="__('Regions')"
					>
						<button
							v-for="card in overview.regions"
							:key="card.name"
							type="button"
							class="flex flex-col gap-0.75 rounded-4 border bg-vecto-raised px-3 py-2.25 text-left"
							:class="card.name === summary?.name ? 'border-vecto-ink' : 'border-vecto-line'"
							:aria-pressed="card.name === summary?.name"
							:data-region="card.name"
							@click="choose(card.name)"
						>
							<span class="flex items-center justify-between gap-2">
								<span class="flex items-center gap-1.5 font-semibold">
									{{ card.region_name || card.name }}
									<ToneBadge v-if="card.is_default" :label="__('Default')" tone="info" />
								</span>
								<ToneBadge
									:label="card.enabled ? __('Active') : __('Off')"
									:tone="card.enabled ? 'success' : 'neutral'"
								/>
							</span>
							<span class="text-meta text-vecto-ink-muted">{{ card.provider }}</span>
							<span class="text-meta text-vecto-ink-muted">{{ cardLine(card) }}</span>
						</button>
					</div>

					<!-- Two tabs (boards 168, 186): the registry checks and the policy, underlined as on the load page. -->
					<Tabs v-if="summary" v-model="tab" class="flex flex-col gap-3">
						<TabList
							:aria-label="__('Region Sections')"
							class="h-9 shrink-0 !gap-4.5 border-b border-vecto-line px-0.5 [&>div]:!h-0.5 [&>div]:!bg-vecto-ink"
						>
							<TabTrigger value="checks" class="h-9 !px-0.5 [&>span]:!h-full">
								{{ checksTabLabel }}
							</TabTrigger>
							<TabTrigger value="policy" class="h-9 !px-0.5 [&>span]:!h-full">
								{{ __("Compliance Policy") }}
							</TabTrigger>
						</TabList>
						<TabPanel value="policy" class="[&[hidden]]:hidden">
							<PolicySection
								v-if="summary.policy"
								v-model:draft="policyDraft"
								:policy="summary.policy"
								:region-title="regionTitle"
								:regulator="summary.regulator"
								@saved="onPolicySaved"
							/>
						</TabPanel>
						<TabPanel value="checks" class="[&[hidden]]:hidden">
							<div
								class="grid grid-cols-1 items-start gap-3 xl:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]"
							>
								<!-- Settings (boards 168-171, 175) -->
								<section
									class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
									aria-labelledby="cr-settings"
									data-part="vecto.settings.compliance.region"
								>
									<div
										class="flex items-center gap-2 border-b border-vecto-line px-3.5 py-2.5"
									>
										<h2 id="cr-settings" class="flex-1 font-semibold">
											{{ __("{0} · Settings", [summary.region_name || summary.name]) }}
										</h2>
										<span class="text-meta text-vecto-ink-muted">
											{{ __("Provider {0}", [summary.provider]) }}
										</span>
									</div>

									<div :class="ROW">
										<span class="font-medium">{{ __("Enabled") }}</span>
										<span :class="HELP">{{
											__("Checks run only when the region is on and has a web key.")
										}}</span>
										<span :class="CTRL">
											<Switch
												v-if="editable"
												v-model="draft.enabled"
												:aria-label="__('Enabled')"
											/>
											<span v-else class="font-medium">{{
												showSetting("enabled", draft.enabled)
											}}</span>
										</span>
									</div>

									<div
										v-if="editable"
										:class="ROW"
										data-part="vecto.settings.compliance.web-key"
									>
										<span class="flex items-center gap-2 font-medium">
											{{ __("Web Key") }}
											<ToneBadge :label="key.label" :tone="key.tone" />
										</span>
										<span :class="HELP">{{ keyHelp(summary, draft) }}</span>
										<span :class="CTRL">
											<template v-if="draft.web_key === null">
												<Button
													v-if="summary.web_key.set"
													icon="lucide-refresh-cw"
													:aria-label="__('Replace Web Key')"
													:tooltip="__('Replace Web Key')"
													@click="draft.web_key = ''"
												/>
												<Button
													v-else
													:label="__('Add Key')"
													@click="draft.web_key = ''"
												/>
											</template>
											<template v-else>
												<TextInput
													v-model="draft.web_key"
													type="password"
													autocomplete="new-password"
													class="w-40"
													:aria-label="__('New Web Key')"
													:placeholder="__('Paste the new web key')"
												/>
												<Button
													variant="ghost"
													:label="__('Cancel')"
													@click="draft.web_key = null"
												/>
											</template>
										</span>
									</div>

									<div v-for="n in NUMBER_ROWS" :key="n.field" :class="ROW">
										<span class="font-medium">{{ SETTING_LABELS[n.field] }}</span>
										<span :class="HELP">{{ n.help }}</span>
										<span :class="CTRL">
											<TextInput
												v-if="editable"
												:model-value="draft[n.field]"
												inputmode="numeric"
												class="w-20 [&_input]:text-right"
												:aria-label="SETTING_LABELS[n.field]"
												@update:model-value="
													(v: string) => (draft[n.field] = digits(String(v)))
												"
											/>
											<span v-else class="font-medium">{{
												n.unit(draft[n.field])
											}}</span>
										</span>
									</div>

									<div :class="ROW">
										<span class="font-medium">{{
											__("When FMCSA Says It Can't Operate")
										}}</span>
										<span :class="HELP">
											{{ __("Required by law: no one can override it.") }}
										</span>
										<span :class="CTRL">
											<span class="inline-flex items-center gap-1.5 font-medium">
												<VIcon
													name="lock"
													:size="12"
													:stroke-width="2"
													class="text-vecto-ink-secondary"
												/>
												{{ __(summary.settings.cant_operate_state) }}
											</span>
										</span>
									</div>

									<div :class="ROW">
										<span class="font-medium">{{
											SETTING_LABELS.require_fresh_check
										}}</span>
										<span :class="HELP">
											{{
												draft.require_fresh_check
													? __(
															"On: a tender to an out-of-date carrier runs a check first. Turn off on test sites without an FMCSA key.",
														)
													: __(
															"Off: the tender preview warns, and the tender goes ahead.",
														)
											}}
										</span>
										<span :class="CTRL">
											<Switch
												v-if="editable"
												v-model="draft.require_fresh_check"
												:aria-label="SETTING_LABELS.require_fresh_check"
											/>
											<span v-else class="font-medium">
												{{
													showSetting(
														"require_fresh_check",
														draft.require_fresh_check,
													)
												}}
											</span>
										</span>
									</div>

									<div :class="ROW">
										<span class="font-medium">{{ SETTING_LABELS.recheck_daily }}</span>
										<span :class="HELP">
											{{
												__(
													"Once a day, with the daily background jobs: oldest check first, skipping checks still fresh.",
												)
											}}
										</span>
										<span :class="CTRL">
											<Switch
												v-if="editable"
												v-model="draft.recheck_daily"
												:aria-label="SETTING_LABELS.recheck_daily"
											/>
											<span v-else class="font-medium">
												{{ showSetting("recheck_daily", draft.recheck_daily) }}
											</span>
										</span>
									</div>

									<div :class="ROW">
										<span class="font-medium">{{
											SETTING_LABELS.daily_check_limit
										}}</span>
										<span :class="HELP">{{
											__("FMCSA calls per run. The rest wait for the next day.")
										}}</span>
										<span :class="CTRL">
											<TextInput
												v-if="editable"
												:model-value="draft.daily_check_limit"
												inputmode="numeric"
												class="w-20 [&_input]:text-right"
												:aria-label="SETTING_LABELS.daily_check_limit"
												@update:model-value="
													(v: string) =>
														(draft.daily_check_limit = digits(String(v)))
												"
											/>
											<span v-else class="font-medium">
												{{ __("{0} carriers", [draft.daily_check_limit]) }}
											</span>
										</span>
									</div>

									<div :class="FOOT">
										<template v-if="editable">
											<span class="text-meta text-vecto-ink-muted">{{
												footNote(changeCount)
											}}</span>
											<span class="flex-1" />
											<Button
												v-if="changeCount"
												variant="ghost"
												:label="__('Discard')"
												@click="discard"
											/>
											<Button
												variant="solid"
												:label="__('Save Changes')"
												:disabled="!changeCount"
												@click="saving = true"
											/>
										</template>
										<span v-else class="text-meta text-vecto-ink-muted">
											{{
												__(
													"You can see these settings. Only a TMS Admin or System Manager can change them or run a check. The web key isn't shown to you.",
												)
											}}
										</span>
									</div>
								</section>

								<div class="flex min-w-0 flex-col gap-3">
									<!-- Last run (boards 168, 172-174) -->
									<section
										class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised pb-3"
										aria-labelledby="cr-run"
										data-part="vecto.settings.compliance.last-run"
										:data-run-status="summary.last_run?.status ?? 'none'"
									>
										<div class="flex items-center gap-2 px-3.5 pb-0.5 pt-2.5">
											<h2 id="cr-run" class="font-semibold">{{ run.title }}</h2>
											<ToneBadge v-if="run.state" :label="run.state" :tone="run.tone" />
											<span class="flex-1" />
											<Button
												v-if="summary.can_edit"
												:label="summary.running ? __('Running…') : __('Run Now')"
												:disabled="!!blocker"
												:tooltip="blocker || __('Preview the run, then start it')"
												@click="running = true"
											/>
										</div>
										<div class="px-3.5 text-meta text-vecto-ink-muted">
											{{ run.when }}
										</div>
										<div
											v-if="blocker && !summary.running && summary.can_edit"
											class="mx-3.5 mt-2.5 rounded-3 bg-vecto-hover px-2.5 py-2 text-meta text-vecto-ink-secondary"
										>
											{{
												__("Run Now needs the region on and a web key: {0}.", [
													blocker.charAt(0).toLowerCase() + blocker.slice(1),
												])
											}}
										</div>
										<div
											v-if="run.progress"
											class="mx-3.5 mt-2.5 h-1 overflow-hidden rounded-1 bg-vecto-line"
											role="progressbar"
											:aria-label="__('Carriers checked')"
											aria-valuemin="0"
											:aria-valuemax="run.progress.total"
											:aria-valuenow="run.progress.done"
										>
											<span
												class="block h-full bg-vecto-ink-secondary"
												:style="{
													width: `${Math.round((100 * run.progress.done) / run.progress.total)}%`,
												}"
											/>
										</div>
										<div
											v-if="run.stop"
											role="alert"
											class="mx-3.5 mt-2.5 rounded-3 bg-vecto-danger-tint px-2.5 py-2 text-meta text-vecto-danger-ink"
										>
											<b class="font-semibold">{{ run.stop }}</b>
											{{
												__(
													"It runs again tomorrow, or now with Run Now. If it keeps happening, ask whoever runs your servers to allow FMCSA's address.",
												)
											}}
										</div>
										<div
											v-if="run.stats.length"
											class="grid grid-cols-3 gap-2 px-3.5 py-2.5"
										>
											<div
												v-for="s in run.stats"
												:key="s.label"
												class="flex flex-col gap-px rounded-3 border border-vecto-line px-2.5 py-2"
											>
												<span class="text-meta text-vecto-ink-muted">{{
													s.label
												}}</span>
												<b class="text-[18px] font-semibold leading-[22px]">{{
													s.value
												}}</b>
												<span class="text-label text-vecto-ink-muted">{{
													s.note
												}}</span>
											</div>
										</div>
										<div class="px-3.5 pt-1 text-meta text-vecto-ink-muted">
											{{ run.foot }}
										</div>
									</section>

									<!-- Carriers affected now (board 168) -->
									<section
										class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
										aria-labelledby="cr-affected"
										data-part="vecto.settings.compliance.affected"
									>
										<h2
											id="cr-affected"
											class="border-b border-vecto-line px-3.5 py-2.5 font-semibold"
										>
											{{ __("Carriers Affected Now") }}
										</h2>
										<dl>
											<div
												v-for="a in affected"
												:key="a.label"
												class="flex justify-between gap-2.5 border-b border-vecto-line px-3.5 py-1.75 last:border-b-0"
											>
												<dt>{{ a.label }}</dt>
												<dd class="font-medium">{{ a.value }}</dd>
											</div>
										</dl>
									</section>
								</div>
							</div>
						</TabPanel>
					</Tabs>
					<ErrorState v-if="error" :error="error" />
				</template>
			</div>
		</div>

		<!-- Save (board 170): the server's preview, then Save Settings (buttons name the action). -->
		<WritePreviewDialog
			v-if="summary"
			v-model:open="saving"
			:method="UPDATE_METHOD"
			:args="{ region: summary.name, changes, modified: summary.modified }"
			:title="__('Save Region Settings')"
			:subtitle="`${summary.region_name || summary.name} · ${summary.provider}`"
			:confirm-label="__('Save Settings')"
			:label="(f: string) => SETTING_LABELS[f] ?? f"
			:show="showSetting"
			@done="onSaved"
		>
			<template #preview="{ result }">
				<p v-for="t in effectsOf(result)" :key="t" class="text-vecto-ink-secondary">{{ t }}</p>
			</template>
		</WritePreviewDialog>

		<!-- Default Region (board 190): the effect on carriers with no USDOT or MC, then Set Default Region. -->
		<WritePreviewDialog
			v-if="defaultTo"
			v-model:open="settingDefault"
			:method="SET_DEFAULT_METHOD"
			:args="{ region: defaultTo }"
			:title="__('Make {0} the Default Region?', [regionName(defaultTo)])"
			:subtitle="__('Carriers with no USDOT or MC use its policy.')"
			:confirm-label="__('Set Default Region')"
			:label="() => __('Default Region')"
			:show="(_f: string, v: unknown) => (v ? regionName(String(v)) : '—')"
			@done="onDefaultSet"
		>
			<template #preview="{ result }">
				<PolicyEffect :result="result" :skip="1" />
			</template>
		</WritePreviewDialog>

		<!-- Run Now (board 172): who is due, then Start Run. -->
		<WritePreviewDialog
			v-if="summary"
			v-model:open="running"
			:method="RUN_METHOD"
			:args="{ region: summary.name }"
			:title="__('Run the FMCSA Check Now')"
			:subtitle="
				__('{0} · the same run as the daily check, started by you', [
					summary.region_name || summary.name,
				])
			"
			:confirm-label="__('Start Run')"
			:label="(f: string) => f"
			:show="(_f: string, v: unknown) => String(v)"
			@done="onStarted"
		>
			<template #preview="{ result }">
				<p v-for="t in effectsOf(result)" :key="t" class="text-vecto-ink-secondary">{{ t }}</p>
				<p class="text-meta text-vecto-ink-muted">
					{{ __("One run per region at a time. You can leave the page while it runs.") }}
				</p>
			</template>
		</WritePreviewDialog>
	</div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { RouterLink, onBeforeRouteLeave, useRouter } from "vue-router"
import {
	Button,
	Dropdown,
	Switch,
	TabList,
	TabPanel,
	TabTrigger,
	Tabs,
	TextInput,
	Tooltip,
	dialog,
	toast,
} from "frappe-ui"
import PolicyEffect from "@/components/compliance/PolicyEffect.vue"
import PolicySection from "@/components/compliance/PolicySection.vue"
import {
	SET_DEFAULT_METHOD,
	policyChanges,
	policyDraftOf,
	type Policy,
	type PolicyDraft,
} from "@/compliancePolicy"
import EmptyState from "@/components/EmptyState.vue"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import VIcon from "@/components/VIcon.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { get, type ApiError } from "@/api"
import {
	GET_METHOD,
	POLL_MS,
	RUN_METHOD,
	SETTING_LABELS,
	UPDATE_METHOD,
	cardLine,
	changesOf,
	digits,
	draftOf,
	footNote,
	keyHelp,
	keyState,
	runBlocker,
	runPanel,
	showSetting,
	withProgress,
	type Draft,
	type RegionsOverview,
} from "@/complianceRegion"
import { useSession } from "@/stores/session"
import { __ } from "@/translate"
import { status as realtimeStatus, useLive } from "@/realtime"
import type { WriteResult } from "@/writeFlow"

const ROW =
	"grid grid-cols-[minmax(0,1fr)_220px] items-center gap-x-4 gap-y-1 border-b border-vecto-line px-3.5 py-2.25"
const HELP = "col-start-1 text-meta text-vecto-ink-muted"
const CTRL = "col-start-2 row-span-2 row-start-1 flex min-w-0 items-center justify-end gap-2"
const FOOT = "flex items-center gap-2 bg-vecto-surface px-3.5 py-2.5"

type NumberField = "freshness_hours" | "timeout_seconds"
const NUMBER_ROWS: { field: NumberField; help: string; unit: (v: string) => string }[] = [
	{
		field: "freshness_hours",
		help: __("A check older than this is out of date."),
		unit: (v) => __("{0} hours", [v]),
	},
	{
		field: "timeout_seconds",
		help: __("How long one FMCSA call may take."),
		unit: (v) => __("{0} seconds", [v]),
	},
]

const session = useSession()
const router = useRouter()
const overview = ref<RegionsOverview | null>(null)
const loading = ref(false)
const error = ref<ApiError | null>(null)
const draft = ref<Draft>({
	enabled: false,
	freshness_hours: "",
	timeout_seconds: "",
	require_fresh_check: false,
	recheck_daily: false,
	daily_check_limit: "",
	web_key: null,
})
const saving = ref(false)
const running = ref(false)
const tab = ref<"checks" | "policy">("checks")
const policyDraft = ref<PolicyDraft>({})
const settingDefault = ref(false)
const defaultTo = ref<string | null>(null)

const summary = computed(() => overview.value?.region ?? null)
const regionTitle = computed(() => summary.value?.region_name || summary.value?.name || "")
const editable = computed(() => !!summary.value?.can_edit)
const changes = computed(() => (summary.value ? changesOf(summary.value.settings, draft.value) : {}))
const policyChangeCount = computed(() =>
	summary.value?.policy ? policyChanges(summary.value.policy, policyDraft.value).length : 0,
)
// Unsaved work on either tab: leaving asks first.
const changeCount = computed(() => Object.keys(changes.value).length + policyChangeCount.value)
const checksTabLabel = computed(() =>
	summary.value?.regulator ? __("{0} Checks", [summary.value.regulator]) : __("Registry Checks"),
)
const regionName = (name: string) => {
	const card = overview.value?.regions.find((r) => r.name === name)
	return card?.region_name || name
}
const defaultTitle = computed(() => {
	const card = overview.value?.regions.find((r) => r.is_default)
	return card ? card.region_name || card.name : __("None")
})
// Only active regions can be the default (board 190).
const DEFAULT_HELP = __(
	"Carriers with no USDOT or MC use this region's policy, so insurance and document rules still apply to them.",
)
const defaultOptions = computed(() =>
	(overview.value?.regions ?? []).map((r) => ({
		label: r.is_default
			? __("{0} · Default", [r.region_name || r.name])
			: r.enabled
				? r.region_name || r.name
				: __("{0} · Not available yet", [r.region_name || r.name]),
		disabled: !r.enabled || r.is_default,
		onClick: () => {
			defaultTo.value = r.name
			settingDefault.value = true
		},
	})),
)
const key = computed(() => keyState(summary.value!, draft.value))
const run = computed(() => runPanel(summary.value!, session.boot?.user ?? ""))
const blocker = computed(() => (summary.value ? runBlocker(summary.value) : null))
const affected = computed(() => {
	const a = summary.value!.affected
	return [
		{ label: __("Active carriers with a USDOT or MC"), value: String(a.active_with_id) },
		{ label: __("Out of date or never checked"), value: String(a.out_of_date) },
		{ label: __("Blocked by FMCSA"), value: String(a.blocked_by_registry) },
		{
			label: __("Due in the next daily run"),
			value: summary.value!.settings.recheck_daily
				? __("up to {0}", [summary.value!.settings.daily_check_limit])
				: __("Re-check Daily is off"),
		},
	]
})

const effectsOf = (result: WriteResult | null) =>
	((result?.preview as { notifications?: string[] } | null)?.notifications ?? []) as string[]

// `progressOnly`: the poll while a run is going. With unsaved changes it takes only the run and the counts, so the
// draft keeps the settings and `modified` it was made from: a save then can't undo someone else's change unseen, and
// the server still refuses it with REGION_CHANGED.
async function load(region?: string, progressOnly = false) {
	loading.value = true
	try {
		const got = await get<RegionsOverview>(GET_METHOD, region ? { region } : {})
		error.value = null
		const mine = overview.value?.region
		if (progressOnly && changeCount.value && mine && got.region?.name === mine.name) {
			overview.value = { ...got, region: withProgress(mine, got.region) }
			return
		}
		// Same region: a draft with unsaved changes is kept, so saving one tab never drops the other tab's edits.
		const same = !!mine && got.region?.name === mine.name
		const keepSettings = same && Object.keys(changes.value).length > 0
		const keepPolicy = same && policyChangeCount.value > 0
		overview.value = got
		if (got.region && !keepSettings) draft.value = draftOf(got.region.settings)
		if (got.region?.policy && !keepPolicy) policyDraft.value = policyDraftOf(got.region.policy)
	} catch (e) {
		error.value = e as ApiError
	} finally {
		loading.value = false
	}
}

// Leaving with unsaved changes asks first, as the record forms do.
function askDiscard(then: () => void) {
	if (!changeCount.value) return then()
	dialog.danger({
		title: __("Discard unsaved changes?"),
		message: __("Your changes to {0} haven't been saved. If you leave now they are lost.", [
			regionTitle.value,
		]),
		confirmLabel: __("Discard Changes"),
		cancelLabel: __("Keep Editing"),
		onConfirm: () => {
			discard()
			then()
		},
	})
}

function choose(region: string) {
	if (region === summary.value?.name) return
	askDiscard(() => load(region))
}

onBeforeRouteLeave((to) => {
	if (!changeCount.value) return true
	askDiscard(() => router.push(to.fullPath))
	return false
})

function discard() {
	if (summary.value) draft.value = draftOf(summary.value.settings)
	if (summary.value?.policy) policyDraft.value = policyDraftOf(summary.value.policy)
}

function onPolicySaved(result: WriteResult) {
	const policy = result.policy as Policy | undefined
	if (policy && overview.value?.region) {
		overview.value.region.policy = policy
		policyDraft.value = policyDraftOf(policy)
	}
	load(summary.value?.name)
}

function onDefaultSet() {
	toast.success(__("{0} is the default region", [regionName(defaultTo.value ?? "")]))
	load(summary.value?.name)
}

function onSaved(result: WriteResult) {
	const n = Object.keys(changes.value).length
	toast.success(
		n === 1
			? __("{0} region saved · 1 change", [regionTitle.value])
			: __("{0} region saved · {1} changes", [regionTitle.value, n]),
	)
	if (result.region && overview.value) {
		overview.value.region = result.region as RegionsOverview["region"]
		draft.value = draftOf(overview.value.region!.settings)
	}
	load(summary.value?.name)
}

function onStarted() {
	toast.success(__("Run started for {0} · you can leave this page", [regionTitle.value]))
	load(summary.value?.name, true)
}

// A run's progress arrives as the run's change events (brief 0031): the screen reads again, keeping what's being
// edited. Without realtime, while a run is going it asks every few seconds instead.
useLive(
	() => load(summary.value?.name, true),
	() => ({ doctypes: ["Compliance Run"] }),
)
let timer: ReturnType<typeof setInterval> | null = null
watch(
	() => !!summary.value?.running && realtimeStatus.value !== "live",
	(poll) => {
		if (timer) clearInterval(timer)
		timer = poll ? setInterval(() => load(summary.value?.name, true), POLL_MS) : null
	},
)

// Closing or reloading the tab with unsaved changes: the browser asks.
function onBeforeUnload(event: BeforeUnloadEvent) {
	if (changeCount.value) event.preventDefault()
}
onMounted(() => {
	load()
	window.addEventListener("beforeunload", onBeforeUnload)
})
onBeforeUnmount(() => {
	if (timer) clearInterval(timer)
	window.removeEventListener("beforeunload", onBeforeUnload)
})
</script>
