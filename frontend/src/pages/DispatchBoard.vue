<template>
	<!-- Dispatch Board (brief 0036, boards 43, 44, 110, 118, 119): a day's pickups. Needs a Carrier is pinned on top
	     with the best match and an inline tender; Pickups by Time shows every load by state; the side panel holds
	     carriers' truck posts matched to open loads, and the company's own fleet. -->
	<div class="flex h-full min-h-0 flex-col" data-part="vecto.dispatch.board">
		<Teleport defer to="#page-actions">
			<Button
				v-if="canCreateLoad"
				variant="solid"
				:label="__('New Load')"
				:tooltip="__('New Load (N)')"
				@click="newLoadOpen = true"
			/>
		</Teleport>
		<NewLoadDialog v-if="canCreateLoad" v-model:open="newLoadOpen" @created="onLoadCreated" />

		<div
			role="toolbar"
			:aria-label="__('Dispatch Board Toolbar')"
			class="flex min-h-10 shrink-0 flex-wrap items-center gap-2 border-b border-vecto-line bg-vecto-raised px-3 py-1.5"
		>
			<TabButtons v-model="day" :options="dayOptions" :aria-label="__('Day')" />
			<TabButtons v-model="scope" :options="scopeOptions" :aria-label="__('Loads')" />
			<span class="flex-1" />
			<ul class="flex flex-wrap items-center gap-3.5" :aria-label="__('Day Totals')">
				<li v-for="kpi in kpis" :key="kpi.key" class="flex items-center gap-1.5">
					<span class="size-1.5 rounded-full" :class="kpi.dot" aria-hidden="true" />
					<span class="text-vecto-ink-secondary">{{ kpi.label }}</span>
					<span class="font-semibold tabular-nums">{{ board ? kpi.value : "–" }}</span>
				</li>
			</ul>
		</div>

		<div class="flex min-h-0 flex-1">
			<main class="flex min-w-0 flex-1 flex-col gap-3 overflow-auto p-3" :aria-busy="loading">
				<ErrorState v-if="error" :error="error" />

				<!-- Loading (board 119) -->
				<template v-else-if="!board">
					<div
						v-for="n in 2"
						:key="n"
						class="rounded-5 border border-vecto-line bg-vecto-raised p-3.5"
					>
						<div class="mb-3 h-3.5 w-40 animate-pulse rounded-2 bg-vecto-surface" />
						<div
							v-for="r in 3"
							:key="r"
							class="mb-2 h-10 animate-pulse rounded-3 bg-vecto-surface"
						/>
					</div>
				</template>

				<!-- Nothing picks up on the day (board 118) -->
				<div
					v-else-if="!board.counts.pickups"
					class="flex flex-1 flex-col items-center justify-center gap-2 rounded-5 border border-vecto-line bg-vecto-raised p-10 text-center"
				>
					<p class="font-semibold">
						{{ day === today ? __("No Pickups Today") : __("No Pickups on {0}", [dayName]) }}
					</p>
					<p class="max-w-sm text-meta text-vecto-ink-muted">
						{{
							__(
								"Loads show here once they have a pickup date on this day. Pick another day above, or create a load.",
							)
						}}
					</p>
					<Button v-if="canCreateLoad" :label="__('New Load')" @click="newLoadOpen = true" />
				</div>

				<template v-else>
					<p
						v-if="board.truncated"
						role="note"
						class="rounded-4 bg-vecto-warning-tint px-3 py-2 text-meta text-vecto-warning-ink"
						data-part="vecto.dispatch.truncated"
					>
						{{
							__(
								"Showing the first {0} of {1} pickups by load number. The totals above count them all; use My Loads to narrow the board.",
								[String(board.shown), String(board.counts.pickups)],
							)
						}}
					</p>
					<!-- Needs a Carrier (boards 43, 44) -->
					<section
						v-if="board.needs_carrier.length"
						aria-labelledby="needs-carrier"
						class="overflow-clip rounded-5 border border-vecto-line bg-vecto-raised"
						data-part="vecto.dispatch.needs-carrier"
					>
						<div class="flex items-center gap-2 px-3.5 pb-1.5 pt-3">
							<span class="size-1.5 rounded-full bg-vecto-warning" aria-hidden="true" />
							<h2 id="needs-carrier" class="flex-1 font-semibold">
								{{ __("Needs a Carrier · {0}", [String(board.needs_carrier.length)]) }}
							</h2>
							<span class="text-meta text-vecto-ink-muted">
								{{ __("Pinned to the top until covered · soonest pickup first") }}
							</span>
						</div>
						<div
							class="grid grid-cols-[5.5rem_minmax(0,1fr)_7rem_7.5rem_auto] gap-x-3 border-b border-vecto-line px-3.5 pb-1.5 text-meta text-vecto-ink-muted"
							aria-hidden="true"
						>
							<span>{{ __("Load") }}</span><span>{{ __("Lane") }}</span
							><span>{{ __("Pickup") }}</span
							><span>{{ __("Sell · Target") }}</span
							><span />
						</div>
						<ul>
							<li
								v-for="row in board.needs_carrier"
								:key="row.load"
								class="grid grid-cols-[5.5rem_minmax(0,1fr)_7rem_7.5rem_auto] items-center gap-x-3 border-b border-vecto-line px-3.5 py-2.5 last:border-b-0"
							>
								<RouterLink
									:to="{ name: 'load', params: { loadRef: row.load_number } }"
									class="font-medium hover:underline"
									>{{ row.load_number }}</RouterLink
								>
								<div class="min-w-0">
									<div class="truncate font-medium">
										{{ lane(row.origin_place, row.destination_place) }}
									</div>
									<div class="truncate text-meta text-vecto-ink-muted">
										{{ laneMeta(row) }}
									</div>
									<div class="mt-0.5 flex min-w-0 items-center gap-1.5 text-meta">
										<VectoSparkle :size="11" class="shrink-0" />
										<template v-if="row.tender">
											<span class="truncate">
												{{
													__("Tendered to {0} · {1}", [
														row.tender.carrier_title,
														money(row.tender.offered_rate, row.currency),
													])
												}}
											</span>
										</template>
										<template v-else-if="row.match">
											<span class="shrink-0 font-medium">
												{{ row.match.carrier_title }} ·
												{{ money(row.match.offer, row.currency) }}
											</span>
											<span
												class="truncate"
												:class="
													row.match.compliance === 'review'
														? 'text-vecto-warning-ink'
														: 'text-vecto-ink-secondary'
												"
												>{{ matchFacts(row.match) }}</span
											>
										</template>
										<template v-else>
											<span class="shrink-0 font-medium">{{
												__("No compliant match yet")
											}}</span>
											<span class="truncate text-vecto-ink-secondary">
												{{ __("Post to a load board or widen the search") }}
											</span>
										</template>
									</div>
								</div>
								<div>
									<div class="tabular-nums">{{ pickupText(row.pickup_local) }}</div>
									<div
										class="text-meta"
										:class="
											dueSoon(row.due_minutes)
												? 'text-vecto-warning-ink'
												: 'text-vecto-ink-muted'
										"
									>
										{{ dueText(row.due_minutes) }}
									</div>
								</div>
								<div class="tabular-nums">
									<div>{{ money(row.total_sell, row.currency) }}</div>
									<div class="text-meta text-vecto-ink-muted">
										{{ __("Target {0}", [money(row.target_buy, row.currency)]) }}
									</div>
								</div>
								<div class="flex items-center justify-end gap-1.5">
									<template v-if="row.tender">
										<Button
											v-if="board.can_tender"
											:label="__('Withdraw')"
											@click="openAnswer('cancel', row)"
										/>
										<Button
											v-if="board.can_tender"
											variant="solid"
											:label="__('Mark Accepted')"
											@click="openAnswer('accept', row)"
										/>
									</template>
									<template v-else>
										<Button
											:label="__('Find Carriers')"
											@click="
												router.push({
													name: 'load',
													params: { loadRef: row.load_number, tab: 'tender' },
												})
											"
										/>
										<Button
											v-if="board.can_tender"
											variant="solid"
											:label="__('Tender')"
											:disabled="!row.match"
											:tooltip="row.match ? undefined : __('No carrier to tender yet')"
											@click="openTender(row, row.match!, row.match!.offer)"
										/>
									</template>
								</div>
							</li>
						</ul>
					</section>

					<!-- Pickups by Time -->
					<section
						aria-labelledby="pickups-by-time"
						class="overflow-clip rounded-5 border border-vecto-line bg-vecto-raised"
						data-part="vecto.dispatch.timeline"
					>
						<div
							class="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-vecto-line px-3.5 py-2.5"
						>
							<h2 id="pickups-by-time" class="flex-1 font-semibold">
								{{ __("Pickups by Time · {0}", [dayName]) }}
							</h2>
							<ul class="flex flex-wrap items-center gap-3 text-meta text-vecto-ink-secondary">
								<li v-for="s in LEGEND" :key="s" class="flex items-center gap-1">
									<span
										class="h-3 w-0.5 rounded-full"
										:class="EDGE[STATES[s].tone]"
										aria-hidden="true"
									/>
									{{ STATES[s].label }}
								</li>
							</ul>
						</div>
						<div
							v-for="row in board.timeline"
							:key="row.hour ?? 'untimed'"
							class="flex gap-3 border-b border-vecto-line px-3.5 py-2 last:border-b-0"
						>
							<div class="w-12 shrink-0 pt-1 text-meta tabular-nums text-vecto-ink-muted">
								{{ row.hour ?? __("No Time") }}
							</div>
							<ul class="flex min-h-9 flex-1 flex-wrap gap-2">
								<li v-for="card in row.cards" :key="card.load" class="w-[13rem]">
									<RouterLink
										:to="{ name: 'load', params: { loadRef: card.load_number } }"
										class="flex flex-col rounded-4 border border-l-[3px] border-vecto-line bg-vecto-raised px-2.5 py-1.5 hover:bg-vecto-surface"
										:class="EDGE_LEFT[STATES[card.state].tone]"
										:data-state="card.state"
									>
										<span class="flex items-center gap-2">
											<span class="flex-1 font-mono text-meta">{{
												card.load_number
											}}</span>
											<span class="truncate text-label" :class="cardTagClass(card)">{{
												cardTag(card)
											}}</span>
										</span>
										<span class="truncate font-medium">
											{{ lane(card.origin_place, card.destination_place) }}
										</span>
										<span class="truncate text-meta text-vecto-ink-muted">{{
											cardFoot(card)
										}}</span>
									</RouterLink>
								</li>
							</ul>
						</div>
					</section>
				</template>
			</main>

			<DispatchSidePanel
				ref="side"
				:day="day"
				:mine="scope === 'mine'"
				:can-tender="!!board?.can_tender"
				:loads="board?.needs_carrier ?? []"
				@offer="(row, option, offer) => openTender(row, option, offer)"
				@changed="refresh(true)"
			/>
		</div>

		<TenderDialog
			v-model:open="tenderOpen"
			:load="tenderLoad ?? { name: '', load_number: '', currency: null }"
			:option="tenderOption"
			:start-offer="tenderOffer"
			@done="onTendered"
		/>

		<WritePreviewDialog
			v-if="answer"
			v-model:open="answerOpen"
			:method="answer.kind === 'accept' ? 'vecto.api.tender.respond' : 'vecto.api.tender.cancel'"
			:args="
				answer.kind === 'accept'
					? {
							tender: answer.row.tender!.tender,
							answer: 'accept',
							expected_rate: answer.row.tender!.offered_rate ?? 0,
						}
					: { tender: answer.row.tender!.tender, reason: withdrawReason.trim() || undefined }
			"
			:title="
				answer.kind === 'accept'
					? __('Mark {0} Accepted', [answer.row.tender!.tender_number])
					: __('Withdraw {0}', [answer.row.tender!.tender_number])
			"
			:subtitle="
				answer.kind === 'accept'
					? __('{0} accepted the offer: the load is covered at {1}.', [
							answer.row.tender!.carrier_title,
							money(answer.row.tender!.offered_rate, answer.row.currency),
						])
					: __('{0} no longer has the offer; the load needs a carrier again.', [
							answer.row.tender!.carrier_title,
						])
			"
			:confirm-label="answer.kind === 'accept' ? __('Confirm Accepted') : __('Confirm Withdraw')"
			:label="previewLabel"
			:show="(field, value) => previewShow(field, value, answer!.row.currency)"
			@done="onAnswered"
		>
			<template v-if="answer.kind === 'cancel'" #default>
				<label class="flex flex-col gap-0.75">
					<span class="text-meta text-vecto-ink-muted">{{ __("Reason") }}</span>
					<Textarea
						v-model="withdrawReason"
						:rows="2"
						:placeholder="__('Why withdraw the offer?')"
					/>
				</label>
			</template>
		</WritePreviewDialog>
	</div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { RouterLink, useRouter } from "vue-router"
import { Button, TabButtons, Textarea, toast } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import VectoSparkle from "@/components/VectoSparkle.vue"
import NewLoadDialog from "@/components/loads/NewLoadDialog.vue"
import TenderDialog from "@/components/loads/TenderDialog.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import DispatchSidePanel from "@/components/dispatch/DispatchSidePanel.vue"
import { ApiError, get } from "@/api"
import { formatAmount, formatMoney } from "@/list/format"
import type { Tone } from "@/list/tones"
import { useLive } from "@/realtime/live"
import { useRefreshModes } from "@/registry/data"
import { useSession } from "@/stores/session"
import { __ } from "@/translate"
import type { ComplianceState } from "@/types"
import {
	dayLabel,
	dueSoon,
	dueText,
	laneMeta,
	LEGEND,
	matchFacts,
	pickupText,
	STATES,
	type Board,
	type BoardCard,
	type NeedsCarrier,
} from "@/modules/dispatch"

const router = useRouter()
const session = useSession()
const canCreateLoad = computed(() => !!session.boot?.can_create_load)

const board = ref<Board | null>(null)
const error = ref<ApiError | null>(null)
const loading = ref(false)
const today = ref<string>("")
const day = ref<string>("")
const scope = ref<"all" | "mine">("all")

const dayOptions = computed(() =>
	(board.value?.days ?? (day.value ? [day.value] : [])).map((d) => ({
		value: d,
		label: dayLabel(d, today.value),
	})),
)
const scopeOptions = [
	{ value: "all", label: __("All Loads") },
	{ value: "mine", label: __("My Loads") },
]
const dayName = computed(() => (day.value === today.value ? __("Today") : dayLabel(day.value, today.value)))

const kpis = computed(() => {
	const c = board.value?.counts
	return [
		{ key: "pickups", label: __("Pickups"), value: c?.pickups ?? 0, dot: "bg-vecto-ink-muted" },
		{ key: "needs", label: __("Needs a Carrier"), value: c?.needs_carrier ?? 0, dot: "bg-vecto-warning" },
		{ key: "not", label: __("Not Dispatched"), value: c?.not_dispatched ?? 0, dot: "bg-vecto-success" },
		{ key: "problems", label: __("Problems"), value: c?.problems ?? 0, dot: "bg-vecto-danger" },
	]
})

let request = 0
async function refresh(quiet = false) {
	const mine = request + 1
	request = mine
	loading.value = true
	if (!quiet) board.value = null
	try {
		const result = await get<Board>("vecto.api.dispatch.board", {
			...(day.value && { day: day.value }),
			mine: scope.value === "mine" ? 1 : 0,
		})
		if (mine !== request) return
		board.value = result
		error.value = null
		if (!today.value) today.value = result.days[0]
		if (!day.value) day.value = result.day
	} catch (e) {
		if (mine === request)
			error.value = e instanceof ApiError ? e : new ApiError([{ code: "ERROR", message: String(e) }])
	} finally {
		if (mine === request) loading.value = false
	}
}
refresh()
watch([day, scope], ([d], [before]) => before !== undefined && d && refresh(), { flush: "post" })

// A change to a load, tender, post or trip reads the board again, unless a dialog is open (decision 3, brief 0031).
const side = ref<InstanceType<typeof DispatchSidePanel> | null>(null)
const refreshModes = useRefreshModes()
useLive(
	() => {
		refresh(true)
		side.value?.refresh()
	},
	() => ({
		doctypes: ["Load Order", "Tender", "Carrier Capacity", "Trip"],
		modes: refreshModes,
		busy: () => loading.value || tenderOpen.value || answerOpen.value || !!side.value?.busy(),
	}),
)

// --- cards ---------------------------------------------------------------------------------------------------
const EDGE: Record<Tone, string> = {
	neutral: "bg-vecto-ink-muted",
	info: "bg-vecto-info",
	warning: "bg-vecto-warning",
	danger: "bg-vecto-danger",
	success: "bg-vecto-success",
}
const EDGE_LEFT: Record<Tone, string> = {
	neutral: "border-l-vecto-ink-muted",
	info: "border-l-vecto-info",
	warning: "border-l-vecto-warning",
	danger: "border-l-vecto-danger",
	success: "border-l-vecto-success",
}
const lane = (from: string | null, to: string | null) => `${from || "—"} → ${to || "—"}`
const money = (value: number | null | undefined, currency: string | null) => formatMoney(value ?? 0, currency)

function cardTag(card: BoardCard): string {
	if (card.state === "problem") return card.problem ?? STATES.problem.label
	if (card.state === "covered") return __("Not Dispatched")
	if (card.state === "dispatched") return __(card.status)
	return STATES[card.state].label
}
function cardTagClass(card: BoardCard): string {
	if (card.state === "problem") return "text-vecto-danger-ink"
	if (card.state === "no_carrier") return "text-vecto-warning-ink"
	return "text-vecto-ink-muted"
}
function cardFoot(card: BoardCard): string {
	if (card.carrier_title) return card.carrier_title
	if (card.tender_carrier_title) return __("Tendered to {0}", [card.tender_carrier_title])
	return __("No carrier yet")
}

// --- tender (board 44) ---------------------------------------------------------------------------------------
type TenderOption = {
	carrier: string
	carrier_title: string
	compliance: ComplianceState
	compliance_reasons: string[]
}
const tenderOpen = ref(false)
const tenderLoad = ref<{ name: string; load_number: string; currency: string | null } | null>(null)
const tenderOption = ref<TenderOption | null>(null)
const tenderOffer = ref<number | null>(null)
function openTender(
	row: Pick<NeedsCarrier, "load" | "load_number" | "currency">,
	option: TenderOption,
	offer: number | null,
) {
	tenderLoad.value = { name: row.load, load_number: row.load_number, currency: row.currency }
	tenderOption.value = option
	tenderOffer.value = offer
	tenderOpen.value = true
}
function onTendered() {
	toast.success(
		__("Tendered {0} to {1}", [
			tenderLoad.value?.load_number ?? "",
			tenderOption.value?.carrier_title ?? "",
		]),
	)
	refresh(true)
	side.value?.refresh()
}

// --- answers on a pending tender -----------------------------------------------------------------------------
const answer = ref<{ kind: "accept" | "cancel"; row: NeedsCarrier } | null>(null)
const answerOpen = ref(false)
const withdrawReason = ref("")
function openAnswer(kind: "accept" | "cancel", row: NeedsCarrier) {
	answer.value = { kind, row }
	withdrawReason.value = ""
	answerOpen.value = true
}
function onAnswered() {
	const a = answer.value
	if (a)
		toast.success(
			a.kind === "accept"
				? __("{0} covered by {1}", [a.row.load_number, a.row.tender!.carrier_title])
				: __("Withdrew {0}", [a.row.tender!.tender_number]),
		)
	refresh(true)
}

const LABELS: Record<string, string> = {
	status: __("Tender Status"),
	status_category: __("Status Category"),
	assigned_carrier: __("Assigned Carrier"),
	total_buy: __("Total Buy"),
	margin: __("Margin"),
	offered_rate: __("Offer"),
	cancel_reason: __("Reason"),
}
const MONEY = new Set(["total_buy", "margin", "offered_rate"])
const previewLabel = (field: string) => LABELS[field] ?? field
function previewShow(field: string, value: unknown, currency: string | null) {
	if (value === null || value === undefined || value === "") return "—"
	if (MONEY.has(field)) return formatAmount(Number(value), currency) // exact: a write preview
	if (field === "assigned_carrier" && answer.value?.row.tender?.carrier === value)
		return answer.value.row.tender.carrier_title
	return __(String(value))
}

// --- new load ------------------------------------------------------------------------------------------------
const newLoadOpen = ref(false)
function onLoadCreated(created: { load: string; load_number: string }, openForm: boolean) {
	if (openForm) {
		router.push({ name: "load", params: { loadRef: created.load_number } })
		return
	}
	toast.success(__("{0} created as Draft", [created.load_number]))
	refresh(true)
}
</script>
