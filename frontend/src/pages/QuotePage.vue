<template>
	<!-- A quote (brief 0041 part 3a, boards 63, 64, 111): Lane and Freight, Price Sources, Accessorials, and the rail
	     with Pricing and This Lane, Last 90 Days. A Draft is edited in place and saved with a preview; while you edit,
	     Pricing shows the server's totals for your edits. Sections have stable IDs (ADR-0010). -->
	<div class="relative flex h-full min-h-0 flex-col bg-vecto-paper text-shell">
		<Teleport defer to="#page-crumb-extra">
			<ToneBadge v-if="quote" :label="quote.status" :tone="quoteTone(quote)" />
			<span v-if="dirty" class="ml-1 flex items-center gap-1.25 text-label text-vecto-ink-muted">
				<span class="size-1.5 rounded-full bg-vecto-warning" aria-hidden="true" />
				{{ __("Unsaved changes") }}
			</span>
		</Teleport>
		<Teleport defer to="#page-actions">
			<template v-if="quote">
				<Dropdown :options="moreActions" placement="right">
					<Button
						variant="ghost"
						icon="lucide-more-horizontal"
						:aria-label="__('More Actions')"
						:tooltip="__('More Actions')"
					/>
				</Dropdown>
				<Button
					v-if="quote.can_edit"
					variant="solid"
					:label="__('Save')"
					:tooltip="__('Save (⌘S)')"
					:disabled="!dirty"
					:loading="save.state.busy && save.state.step === 'idle'"
					@click="startSave"
				/>
			</template>
		</Teleport>

		<ErrorState v-if="error && !quote" :error="error" class="m-4" @retry="fetchQuote" />
		<div v-else-if="!quote" class="flex min-h-0 flex-1" aria-busy="true">
			<div class="flex flex-1 flex-col gap-3 p-4">
				<div class="h-28 animate-pulse rounded-4 bg-vecto-line" />
				<div class="h-56 animate-pulse rounded-4 bg-vecto-line" />
				<div class="h-24 animate-pulse rounded-4 bg-vecto-line" />
			</div>
			<div class="w-[20rem] border-l border-vecto-line p-3.5">
				<div class="h-80 animate-pulse rounded-4 bg-vecto-line" />
			</div>
		</div>
		<template v-else>
			<div
				class="flex min-h-11 items-center gap-3 border-b border-vecto-line bg-vecto-raised px-4 py-2 text-meta text-vecto-ink-secondary"
				data-part="vecto.rating.quote.state"
			>
				<span class="min-w-0 flex-1 truncate">{{ stateLine(shown!) }}</span>
				<RouterLink
					v-if="quote.load_order && quote.load_number"
					:to="{ name: 'load', params: { loadRef: quote.load_number } }"
					class="shrink-0 font-medium text-vecto-ink underline-offset-2 hover:underline"
				>
					{{ __("Open {0}", [quote.load_number]) }}
				</RouterLink>
				<!-- The actions the server offers this user now; they act on the saved quote, so not over unsaved edits. -->
				<div
					v-if="buttons.length"
					class="flex shrink-0 items-center gap-2"
					data-part="vecto.rating.quote.actions"
				>
					<Button
						v-for="(a, i) in buttons"
						:key="a"
						:variant="i === buttons.length - 1 ? 'solid' : 'subtle'"
						:label="ACTION_LABELS[a]"
						:disabled="dirty"
						:tooltip="dirty ? __('Save or discard your changes first') : undefined"
						@click="openAction(a)"
					/>
				</div>
			</div>
			<div class="flex min-h-0 flex-1 overflow-auto">
				<div class="flex min-w-0 flex-1 flex-col gap-3 px-4 py-3.5">
					<div
						v-if="pending || save.state.conflict"
						role="alert"
						class="flex items-center gap-2.5 rounded-4 bg-vecto-warning-tint px-3 py-2.5 text-vecto-warning-ink"
					>
						<span class="lucide-triangle-alert size-4 shrink-0" aria-hidden="true" />
						<span class="flex-1">
							{{
								save.state.conflict
									? __(
											"{0} was changed by someone else after you opened it. Nothing was saved and your edits are kept.",
											[quote.quote_number],
										)
									: __(
											"{0} was changed by someone else. Your unsaved edits are kept until you load the latest.",
											[quote.quote_number],
										)
							}}
						</span>
						<Button :label="__('Load Latest')" :disabled="save.state.busy" @click="loadLatest" />
					</div>
					<div
						v-if="errorList.length"
						role="alert"
						class="flex items-start gap-2.5 rounded-4 bg-vecto-danger-tint px-3 py-2.5 text-vecto-danger-ink"
					>
						<span class="lucide-circle-alert mt-px size-4 shrink-0" aria-hidden="true" />
						<div class="flex-1">
							<div class="font-semibold">{{ __("Fix these before saving") }}</div>
							<div v-for="(message, i) in errorList" :key="i">{{ message }}</div>
						</div>
					</div>
					<!-- Board 64: below the minimum, sending needs a TMS Admin's approval. -->
					<div
						v-if="shown!.below_minimum && shown!.status_category === 'Draft'"
						role="status"
						class="flex items-center gap-3 rounded-4 bg-vecto-warning-tint px-3 py-2.5 text-vecto-warning-ink"
						data-part="vecto.rating.quote.below_minimum"
					>
						<span class="flex-1">
							{{
								__(
									"Margin is {0}%, below the {1}% minimum. Sending needs a TMS Admin's approval.",
									[shown!.margin_pct.toFixed(1), shown!.minimum_pct],
								)
							}}
						</span>
						<Button
							v-if="draft"
							:label="__('Set to {0}% Target', [shown!.target_pct])"
							:disabled="
								estimating ||
								!!estimateProblem ||
								variableCharges ||
								sellForMargin(shown!.target_pct, shown!) === null
							"
							@click="setRates(sellForMargin(shown!.target_pct, shown!), draftBuy)"
						/>
					</div>

					<RecordFieldsSection
						id="vecto.rating.quote.lane"
						v-model:draft="draft"
						:title="__('Lane and Freight')"
						grid="grid-cols-4"
						:fields="laneFields"
						:record="record"
						:editable="!!draft"
						:field-errors="fieldErrors"
					/>
					<QuotePriceSources
						:sources="sources"
						:loading="sourcesLoading"
						:error="sourcesError"
						:currency="quote.currency"
						:picked="picked"
						:editable="!!draft"
						@pick="pickSource"
						@retry="loadSources"
					/>
					<EditableRows
						part="vecto.rating.quote.accessorials"
						:title="__('Accessorials')"
						:add-label="__('Add Accessorial')"
						:empty="__('No accessorials on this quote.')"
						:columns="CHARGE_COLUMNS"
						:rows="draft?.tables.accessorials ?? null"
						:saved="savedCharges"
						:row-errors="{}"
						:error="fieldErrors.accessorials"
						@add="draft?.tables.accessorials.push(newCharge())"
						@remove="(i) => draft?.tables.accessorials.splice(i, 1)"
					/>
				</div>
				<aside
					class="flex w-[21rem] shrink-0 flex-col gap-3 border-l border-vecto-line px-3.5 py-3.5"
					:aria-label="__('Pricing')"
				>
					<QuotePricing
						:quote="shown!"
						:editable="!!draft"
						:sell="draftSell"
						:buy="draftBuy"
						:valid-until="(draft?.fields.valid_until as string) ?? null"
						:fuel-line="
							draft
								? fuelText(sources?.fuel ?? null, quote.currency)
								: __('Fuel: {0}% of linehaul, as quoted.', [String(quote.fuel_percent ?? 0)])
						"
						:pending="estimating"
						:problem="estimateProblem"
						:variable="variableCharges"
						@rates="setRates"
						@valid-until="(v) => draft && (draft.fields.valid_until = v)"
					/>
					<!-- The lane being priced: the draft's, from the latest totals. -->
					<QuoteLaneHistory :history="shown!.lane_history" :aria-busy="estimating || undefined" />
				</aside>
			</div>
		</template>

		<QuoteActionDialog
			v-if="actionQuote && action"
			v-model:open="actionOpen"
			:action="action"
			:quote="actionQuote"
			@done="onActionDone"
		/>
		<SavePreviewDialog
			:open="save.state.step === 'preview'"
			:title="__('Save {0}', [quote?.quote_number || ''])"
			:rows="diffRows"
			:busy="save.state.busy"
			@back="save.reset()"
			@confirm="confirmSave"
		/>
	</div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRouter, type RouteLocationNormalized } from "vue-router"
import { Button, dialog, Dropdown, toast } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import EditableRows, { type RowColumn } from "@/components/form/EditableRows.vue"
import RecordFieldsSection, { type RecordField } from "@/components/form/RecordFieldsSection.vue"
import SavePreviewDialog, { type DiffRow } from "@/components/form/SavePreviewDialog.vue"
import QuoteActionDialog from "@/components/quotes/QuoteActionDialog.vue"
import QuoteLaneHistory from "@/components/quotes/QuoteLaneHistory.vue"
import QuotePriceSources from "@/components/quotes/QuotePriceSources.vue"
import QuotePricing from "@/components/quotes/QuotePricing.vue"
import { ApiError, get } from "@/api"
import { formatAmount, formatDay } from "@/list/format"
import { errorsByField, type PreviewChange } from "@/loadEdit"
import {
	ACTION_LABELS,
	actionButtons,
	BILLABLE_TO,
	fuelText,
	pickedSource,
	quoteTone,
	sellForMargin,
	sourceRates,
	stateLine,
	type PriceSource,
	type PriceSources,
	type QuoteAction,
	type QuoteDetail,
} from "@/modules/quotes"
import type { WriteResult } from "@/writeFlow"
import { createQuoteSave, estimate, newCharge, quoteChanges, quoteDraft, rebase, withPick } from "@/quoteEdit"
import { useLive } from "@/realtime"
import type { RecordDraft } from "@/recordDraft"
import { useRecordTitle } from "@/recordTitle"
import { __ } from "@/translate"
import { loadTypes } from "@/vocabulary"

const props = defineProps<{ quoteRef: string }>()
const router = useRouter()

const quote = ref<QuoteDetail | null>(null)
const error = ref<ApiError | null>(null)
useRecordTitle(
	computed(() => quote.value?.quote_number),
	() => router.currentRoute.value.path,
)

// --- fields -------------------------------------------------------------------------------------------------------
const laneFields = computed<RecordField[]>(() => {
	const uom = (draft.value?.fields.weight_uom as string) || quote.value?.weight_uom
	return [
		{
			key: "shipper",
			label: __("Customer"),
			required: true,
			kind: "link",
			link: { doctype: "Shipper", titleField: "shipper_name" },
		},
		{
			key: "origin",
			label: __("Origin"),
			required: true,
			kind: "link",
			link: { doctype: "TMS Location", titleField: "location_name" },
		},
		{
			key: "destination",
			label: __("Destination"),
			required: true,
			kind: "link",
			link: { doctype: "TMS Location", titleField: "location_name" },
		},
		{
			key: "equipment_type",
			label: __("Equipment Type"),
			kind: "link",
			link: { doctype: "Equipment Type", titleField: "equipment_name" },
			titleKey: "equipment",
		},
		{ key: "load_type", label: __("Mode"), kind: "select", options: loadTypes() },
		{ key: "pickup_date", label: __("Pickup Date"), kind: "date" },
		{ key: "weight", label: uom ? __("Weight ({0})", [uom]) : __("Weight"), kind: "number" },
		{
			key: "commodity",
			label: __("Commodity"),
			kind: "link",
			link: { doctype: "Commodity", titleField: "commodity_name" },
		},
		{
			key: "weight_uom",
			label: __("Weight Unit"),
			kind: "link",
			link: { doctype: "UOM", titleField: "uom_name" },
		},
		{ key: "pieces", label: __("Pieces"), kind: "number" },
		{
			key: "miles",
			label: __("Miles"),
			kind: "number",
			help: __("For rate lines priced per mile"),
		},
		{
			key: "carrier",
			label: __("Carrier"),
			kind: "link",
			link: { doctype: "Carrier", titleField: "carrier_name" },
			help: __(
				"Prices the buy from the carrier's rate sheet. A suggestion only; the load is still tendered.",
			),
		},
		{
			key: "contact",
			label: __("Contact"),
			kind: "link",
			link: { doctype: "Contact", titleField: "full_name" },
			help: __("Who the quote is sent to"),
		},
		{ key: "notes", label: __("Notes"), kind: "textarea", wide: true },
	]
})
const record = computed<Record<string, unknown>>(() => (quote.value ? { ...quote.value } : {}))

const CHARGE_COLUMNS: RowColumn[] = [
	{
		key: "accessorial",
		label: __("Accessorial"),
		width: "26%",
		kind: "link",
		link: { doctype: "Accessorial", titleField: "accessorial_name" },
		required: true,
		strong: true,
	},
	{ key: "quantity", label: __("Quantity"), width: "11%", kind: "number" },
	{ key: "rate", label: __("Rate"), width: "14%", kind: "number" },
	{ key: "carrier_rate", label: __("Carrier Rate"), width: "14%", kind: "number" },
	{ key: "billable_to", label: __("Billable To"), width: "15%", kind: "select", options: BILLABLE_TO },
	{
		key: "total",
		label: __("Total"),
		width: "14%",
		kind: "static",
		align: "right",
		show: (_row, i) => chargeTotal(i),
	},
]
// A charge's totals are the server's, for the draft while editing: the same row of the latest totals.
function chargeTotal(i: number): string {
	// While edits are being priced, or couldn't be, the rows on screen may not be the rows priced: no total yet.
	if (dirty.value && (estimating.value || !estimated.value)) return "—"
	const row = shown.value?.accessorials[i]
	if (!row || row.total === undefined) return "—"
	return formatAmount(row.total, shown.value?.currency ?? null)
}
const savedCharges = computed(() =>
	(quote.value?.accessorials ?? []).map((r) => ({
		...r,
		accessorial: r.accessorial_title || r.accessorial,
		billable_to: __(r.billable_to),
		rate: formatAmount(r.rate ?? 0, quote.value?.currency ?? null),
		carrier_rate: formatAmount(r.carrier_rate ?? 0, quote.value?.currency ?? null),
	})),
)

// --- reading the quote, and keeping it current ---------------------------------------------------------------------
let reads = 0
async function fetchQuote() {
	const mine = ++reads
	const ref_ = props.quoteRef
	try {
		const fresh = await get<QuoteDetail>("vecto.api.quote.get", { name: ref_ })
		if (mine !== reads || ref_ !== props.quoteRef) return // another quote, or a newer read
		error.value = null
		apply(fresh)
	} catch (e) {
		if (mine === reads && ref_ === props.quoteRef)
			error.value =
				e instanceof ApiError ? e : new ApiError([{ code: "LOAD_FAILED", message: String(e) }])
	}
}
// A live read while you edit, or while the save preview is open, waits: your draft, the baseline it compares with
// and the `modified` it saves against stay as you opened them until you load the latest.
const pending = ref<QuoteDetail | null>(null)
let liveReads = 0 // its own count: a live read never drops the answer of a foreground read, nor the other way
async function onLive() {
	const mine = ++liveReads
	const ref_ = props.quoteRef
	try {
		const fresh = await get<QuoteDetail>("vecto.api.quote.get", { name: ref_ })
		if (mine !== liveReads || ref_ !== props.quoteRef || !quote.value) return
		if (fresh.modified === quote.value.modified) {
			// The same version, but what can be done may differ (a draft is judged at today's fuel).
			quote.value.actions = fresh.actions
			return
		}
		if (dirty.value || save.value.state.step !== "idle") pending.value = fresh
		else apply(fresh)
	} catch {
		// A failed background read changes nothing on screen; the next event or poll tries again.
	}
}
useLive(onLive, () => (quote.value ? { doc: { doctype: "Quote", name: quote.value.name } } : null))

/** Show `fresh`. With `keepEdits`, your unsaved changes go on top of it (Load Latest): the baseline and `modified`
 * become the latest, so Save compares with and saves against what is there now. */
function apply(fresh: QuoteDetail, keepEdits = false) {
	++liveReads // a live read started before this version was shown is older than it
	const before = original.value
	const mine = draft.value
	const pick = keepEdits ? sourcePick.value : null
	pending.value = null
	quote.value = fresh
	original.value = fresh.can_edit ? quoteDraft(fresh) : null
	draft.value = fresh.can_edit ? quoteDraft(fresh) : null
	if (keepEdits && before && mine && draft.value) {
		const latest = draft.value
		const { draft: rebased, dropped } = rebase(before, mine, latest)
		draft.value = rebased
		// A price picked in this draft belongs to the lane it was picked on: if someone else moved the lane, it's
		// dropped and the rates count as typed in (Entered); otherwise the pick still stands.
		const laneMoved = LANE_KEYS.some((k) => before.fields[k] !== latest.fields[k])
		if (pick && rebased.fields.price_source === pick && !laneMoved) keptPick = pick
		else if (pick && rebased.fields.price_source === pick) rebased.fields.price_source = "Entered"
		if (dropped.length)
			toast.warning(
				__("Someone else changed {0} too: their version is kept, your edit there was dropped.", [
					dropped.map((f) => LABELS[f] ?? f).join(", "),
				]),
			)
	}
	estimated.value = null
	estimateProblem.value = null
	sourcePick.value = keptPick
	keptPick = null
}
let keptPick: string | null = null

// The latest version can't be edited any more (sent, decided or expired): your edits can't go on it.
function confirmDrop(fresh: QuoteDetail) {
	dialog.danger({
		title: __("This quote can no longer be edited"),
		message: __("{0} is now {1}. Your unsaved changes can't be kept on it.", [
			fresh.quote_number,
			fresh.status,
		]),
		confirmLabel: __("Discard Changes"),
		cancelLabel: __("Keep Editing"),
		onConfirm: () => {
			save.value.reset()
			apply(fresh)
		},
	})
}

async function loadLatest() {
	// A save preview on its way was made from this version's values: it lands first, then Load Latest can run.
	if (save.value.state.busy) return
	if (pending.value) {
		if (!pending.value.can_edit && dirty.value) return confirmDrop(pending.value)
		save.value.reset()
		return apply(pending.value, true)
	}
	const ref_ = props.quoteRef
	try {
		const fresh = await get<QuoteDetail>("vecto.api.quote.get", { name: ref_ })
		if (ref_ !== props.quoteRef) return
		if (!fresh.can_edit && dirty.value) return confirmDrop(fresh)
		save.value.reset() // the conflict stays on screen until the latest version is here
		apply(fresh, true)
	} catch {
		if (ref_ === props.quoteRef) toast.error(__("Couldn't load the latest version. Try again."))
	}
}

const moreActions = computed(() => [
	{
		label: __("Open in Desk"),
		icon: "lucide-external-link",
		onClick: () => quote.value && (window.location.href = `/app/quote/${quote.value.name}`),
	},
])

// --- editing ------------------------------------------------------------------------------------------------------
const original = ref<RecordDraft | null>(null)
const draft = ref<RecordDraft | null>(null)
const save = ref(createQuoteSave(props.quoteRef))
const changes = computed(() =>
	original.value && draft.value ? quoteChanges(original.value, draft.value) : {},
)
const dirty = computed(() => Object.keys(changes.value).length > 0)
// A source picked in this draft is sent even when its name is the saved one (Contract again, on a new lane), so the
// server checks the rates against that source instead of reading them as typed.
const sourcePick = ref<string | null>(null)
const payload = computed(() => withPick(changes.value, sourcePick.value, draft.value?.fields.price_source))
const fieldErrors = computed(() => errorsByField(save.value.state.errors))
const errorList = computed(() => save.value.state.errors.map((e) => e.message))

const num = (v: unknown) => (v === null || v === undefined || v === "" ? null : Number(v))
const draftSell = computed(() => num(draft.value?.fields.quoted_sell_rate))
const draftBuy = computed(() => num(draft.value?.fields.quoted_buy_rate))

/** Rates typed or set to a margin are the quote's own: price source Entered (board 64). */
function setRates(sell: number | null, buy: number | null) {
	if (!draft.value) return
	draft.value.fields.quoted_sell_rate = sell
	draft.value.fields.quoted_buy_rate = buy
	draft.value.fields.price_source = "Entered"
	sourcePick.value = null
}

// --- the server's totals for the draft -----------------------------------------------------------------------------
const estimated = ref<QuoteDetail | null>(null)
const estimating = ref(false)
const estimateProblem = ref<string | null>(null)
const shown = computed(() => (dirty.value ? estimated.value : null) ?? quote.value)
let estimates = 0
let estimateTimer: ReturnType<typeof setTimeout> | undefined
watch(
	// The quote read again (Load Latest) prices the same edits on the new version.
	() => [JSON.stringify(payload.value), quote.value?.modified],
	() => {
		clearTimeout(estimateTimer)
		const mine = ++estimates
		if (!dirty.value || !quote.value) {
			estimating.value = false
			estimated.value = estimateProblem.value = null
			return
		}
		estimating.value = true
		estimateTimer = setTimeout(async () => {
			const q = quote.value
			if (!q || mine !== estimates) return
			try {
				const got = await estimate(q.name, payload.value, q.modified)
				if (mine !== estimates || q !== quote.value) return // newer edits, or the quote was read again
				estimated.value = got.quote ?? null
				estimateProblem.value = null
			} catch (e) {
				if (mine !== estimates || q !== quote.value) return
				estimated.value = null
				const first = e instanceof ApiError ? e.errors[0] : null
				estimateProblem.value =
					first?.code === "NO_CHANGE"
						? null
						: __("The totals can't be worked out yet: {0}", [first?.message ?? String(e)])
			} finally {
				if (mine === estimates) estimating.value = false
			}
		}, 450)
	},
)

// --- price sources ------------------------------------------------------------------------------------------------
const sources = ref<PriceSources | null>(null)
const sourcesLoading = ref(false)
const sourcesError = ref<string | null>(null)
const LANE_KEYS = [
	"origin",
	"destination",
	"shipper",
	"carrier",
	"equipment_type",
	"load_type",
	"pickup_date",
	"miles",
	"weight",
	"weight_uom",
] as const
const laneArgs = computed(() => {
	const source = (draft.value?.fields ?? quote.value ?? {}) as Record<string, unknown>
	const args: Record<string, unknown> = { currency: quote.value?.currency }
	for (const k of LANE_KEYS)
		if (source[k] !== null && source[k] !== undefined && source[k] !== "") args[k] = source[k]
	return args
})
let sourceReads = 0
let sourcesTimer: ReturnType<typeof setTimeout> | undefined
async function loadSources() {
	const mine = ++sourceReads
	const args = laneArgs.value
	if (!args.origin || !args.destination) {
		sources.value = {
			fuel: { percent: null, table_name: null, price: null, price_date: null, reason: null },
			sources: [],
		}
		sourcesLoading.value = false
		sourcesError.value = null
		return
	}
	sourcesLoading.value = true
	try {
		const got = await get<PriceSources>("vecto.api.quote.price_sources", args)
		if (mine !== sourceReads) return // the lane changed since
		sources.value = got
		sourcesError.value = null
	} catch (e) {
		if (mine !== sourceReads) return
		sourcesError.value = e instanceof ApiError ? (e.errors[0]?.message ?? "") : String(e)
	} finally {
		if (mine === sourceReads) sourcesLoading.value = false
	}
}
watch(
	() => (quote.value ? JSON.stringify(laneArgs.value) : null),
	(key, before) => {
		if (!key) return
		clearTimeout(sourcesTimer)
		if (before) {
			// The lane changed: the old lane's prices can't be picked, and an answer still on its way is dropped.
			++sourceReads
			sources.value = null
			if (sourcePick.value && draft.value) {
				draft.value.fields.price_source = "Entered"
				sourcePick.value = null
			}
		}
		sourcesTimer = setTimeout(loadSources, before ? 350 : 0)
	},
)
const picked = computed(() => {
	if (!sources.value) return null
	// A quote that can't be edited marks a source only while it still gives the rates the quote was priced at.
	if (!draft.value) return quote.value ? pickedSource(sources.value.sources, { ...quote.value }) : null
	return pickedSource(sources.value.sources, draft.value.fields)
})
function pickSource(s: PriceSource) {
	if (!draft.value) return
	const next = sourceRates(s, { sell: draftSell.value, buy: draftBuy.value })
	if (!next) return
	Object.assign(draft.value.fields, next)
	sourcePick.value = s.source
}

// --- actions (Send, approval, Won and Lost, Create Load Order) -------------------------------------------------------
const buttons = computed(() => actionButtons(quote.value?.actions))
const action = ref<QuoteAction | null>(null)
const actionOpen = ref(false)
// The quote as it was when the action opened: a live update meanwhile doesn't move its `modified`, so the server
// still refuses the action if someone changed the quote since (RECORD_CHANGED).
const actionQuote = ref<QuoteDetail | null>(null)
function openAction(a: QuoteAction) {
	if (!quote.value) return
	action.value = a
	actionQuote.value = JSON.parse(JSON.stringify(quote.value))
	actionOpen.value = true
}
// The action answers with the quote as it is now: shown at once, so the live event for it finds it current.
function onActionDone(result: WriteResult) {
	const done = action.value
	// Finished after you moved to another quote: that quote and its edits are left alone.
	if (actionQuote.value?.name !== quote.value?.name) return
	const after = result.quote as QuoteDetail | undefined
	// Edits started after the dialog closed, while it finished: they stay, and the banner offers Load Latest.
	if (after && after.name === quote.value?.name) {
		if (dirty.value || save.value.state.step !== "idle") pending.value = after
		else apply(after)
	} else void fetchQuote()
	if (done === "create_load" && result.load_number) {
		toast.success(__("Created {0}", [String(result.load_number)]))
		if (result.suggested_carrier)
			toast.info(__("Tender it from the load: the quote's carrier is suggested, not assigned."))
	} else if (done) toast.success(__("{0}: done", [ACTION_LABELS[done]]))
}

// --- saving -------------------------------------------------------------------------------------------------------
async function startSave() {
	if (!quote.value || !dirty.value || !quote.value.can_edit) return
	if (save.value.state.step !== "idle") return
	const sent = JSON.stringify(payload.value)
	await save.value.runPreview(payload.value, quote.value.modified)
	// Edited while the preview loaded: it shows the older values, so it can't be confirmed.
	if ((save.value.state.step as string) === "preview" && JSON.stringify(payload.value) !== sent) {
		save.value.reset()
		toast.warning(__("You changed the quote while the preview loaded. Save again to see it."))
	}
}

// A new charge with no rate takes its code's; for a Percent of Linehaul code that amount moves with the sell.
const variableCharges = computed(() =>
	(draft.value?.tables.accessorials ?? []).some(
		(r) => r.accessorial && (r.rate === null || r.rate === undefined || r.rate === ""),
	),
)

// A row whose charge code you changed drops the old code's description, rates and billing side, so the server
// fills them from the new code. Back on its saved code, the row gets its saved values again.
let chargeCodes = new Map<string, unknown>()
const codeKey = () =>
	(draft.value?.tables.accessorials ?? []).map((r) => [String(r.key), r.accessorial] as const)
watch(
	() => draft.value,
	() => (chargeCodes = new Map<string, unknown>(codeKey())), // a new draft (loaded, saved, discarded): the baseline
	{ flush: "sync", immediate: true },
)
watch(
	codeKey,
	(rows) => {
		const saved = new Map((original.value?.tables.accessorials ?? []).map((r) => [String(r.key), r]))
		for (const r of draft.value?.tables.accessorials ?? []) {
			const was = chargeCodes.get(String(r.key))
			if (was === undefined || was === r.accessorial) continue
			const before = saved.get(String(r.key))
			const back = before && before.accessorial === r.accessorial
			for (const f of ["description", "rate", "carrier_rate", "billable_to"])
				r[f] = back ? before[f] : null
		}
		chargeCodes = new Map<string, unknown>(rows)
	},
	{ deep: true },
)
async function confirmSave() {
	if (!quote.value) return
	await save.value.confirm(quote.value.modified)
	if (save.value.state.step === "done") {
		const number = quote.value.quote_number
		// The save answers with the quote as saved: shown at once, so the live event for this save finds it current.
		const saved = (save.value.state.result as { quote?: QuoteDetail } | null)?.quote
		save.value.reset()
		if (saved?.name === quote.value.name) apply(saved)
		else await fetchQuote()
		toast.success(__("Saved {0}", [number]))
	}
}

const LABELS: Record<string, string> = {
	shipper: __("Customer"),
	contact: __("Contact"),
	carrier: __("Carrier"),
	origin: __("Origin"),
	destination: __("Destination"),
	equipment_type: __("Equipment Type"),
	load_type: __("Mode"),
	pickup_date: __("Pickup Date"),
	weight: __("Weight"),
	weight_uom: __("Weight Unit"),
	pieces: __("Pieces"),
	miles: __("Miles"),
	commodity: __("Commodity"),
	price_source: __("Price Source"),
	quoted_sell_rate: __("Linehaul Sell"),
	quoted_buy_rate: __("Linehaul Buy"),
	fuel_percent: __("Fuel Surcharge %"),
	fsc_sell: __("Fuel Surcharge Sell"),
	fsc_buy: __("Fuel Surcharge Buy"),
	total_sell: __("Total Sell"),
	total_buy: __("Total Buy"),
	margin: __("Margin"),
	valid_until: __("Valid Until"),
	notes: __("Notes"),
	accessorials: __("Accessorials"),
	currency: __("Currency"),
	rate_sheet_sell: __("Customer Rate Sheet"),
	rate_sheet_buy: __("Carrier Rate Sheet"),
}
const MONEY = new Set([
	"quoted_sell_rate",
	"quoted_buy_rate",
	"fsc_sell",
	"fsc_buy",
	"total_sell",
	"total_buy",
	"margin",
])
const DATES = new Set(["pickup_date", "valid_until"])
const TITLES: Record<string, string> = {
	shipper: "shipper_title",
	carrier: "carrier_title",
	origin: "origin_title",
	destination: "destination_title",
	equipment_type: "equipment_title",
}
function showValue(field: string, value: unknown, side: "from" | "to"): string {
	if (value === null || value === undefined || value === "") return "—"
	if (MONEY.has(field)) return formatAmount(Number(value), quote.value?.currency ?? null)
	if (DATES.has(field)) return formatDay(String(value))
	if (field === "accessorials") {
		const preview = save.value.state.preview as { quote?: QuoteDetail } | null
		const rows = (side === "from" ? quote.value : preview?.quote)?.accessorials ?? []
		return rows.length ? rows.map(chargeLine).join("; ") : __("None")
	}
	if (field === "rate_sheet_sell" || field === "rate_sheet_buy") return sheetText(String(value))
	// A link shows its title: the saved one before, the preview's after.
	const titleKey = TITLES[field]
	const preview = save.value.state.preview as { quote?: QuoteDetail } | null
	const source = side === "from" ? quote.value : preview?.quote
	if (titleKey && source && (source as Record<string, unknown>)[field] === value)
		return String((source as Record<string, unknown>)[titleKey] || value)
	return String(value)
}
// One charge as the preview lists it: code, quantity, the customer and carrier rates, who it's billed to.
function chargeLine(r: QuoteDetail["accessorials"][number]): string {
	const cur = quote.value?.currency ?? null
	return __("{0} × {1}: {2} / {3}, {4}", [
		String(r.accessorial_title || r.accessorial || "—"),
		String(r.quantity ?? 1),
		formatAmount(Number(r.rate ?? 0), cur),
		formatAmount(Number(r.carrier_rate ?? 0), cur),
		String(r.billable_to || "—"),
	])
}
// A rate sheet link reads as its number: the price sources name the sheets on this lane.
function sheetText(id: string): string {
	for (const s of sources.value?.sources ?? [])
		for (const sheet of [s.sheet, s.buy_sheet])
			if (sheet?.name === id) return `${sheet.rate_sheet_number} · ${sheet.rate_sheet_name}`
	return __("A rate sheet")
}
const diffRows = computed<DiffRow[]>(() => {
	const list: PreviewChange[] = save.value.state.preview?.preview?.changes ?? []
	return list.map((c) => ({
		label: LABELS[c.field] ?? c.field,
		from: showValue(c.field, c.from, "from"),
		to: showValue(c.field, c.to, "to"),
	}))
})

// --- leaving with unsaved changes, keyboard -----------------------------------------------------------------------
function guard(to: RouteLocationNormalized) {
	if (!dirty.value) return true
	dialog.danger({
		title: __("Discard unsaved changes?"),
		message: __("Your changes to this quote haven’t been saved. If you leave now they are lost."),
		confirmLabel: __("Discard Changes"),
		cancelLabel: __("Keep Editing"),
		onConfirm: () => {
			if (original.value) draft.value = JSON.parse(JSON.stringify(original.value))
			router.push(to.fullPath)
		},
	})
	return false
}
onBeforeRouteLeave((to) => guard(to))
onBeforeRouteUpdate((to, from) => (to.params.quoteRef === from.params.quoteRef ? true : guard(to)))

function onKey(event: KeyboardEvent) {
	if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
		event.preventDefault()
		if (dirty.value) startSave()
	}
}
function onBeforeUnload(event: BeforeUnloadEvent) {
	if (dirty.value) event.preventDefault()
}
onMounted(() => {
	window.addEventListener("keydown", onKey)
	window.addEventListener("beforeunload", onBeforeUnload)
})
onBeforeUnmount(() => {
	window.removeEventListener("keydown", onKey)
	window.removeEventListener("beforeunload", onBeforeUnload)
	clearTimeout(estimateTimer)
	clearTimeout(sourcesTimer)
})

watch(
	() => props.quoteRef,
	(ref_) => {
		save.value = createQuoteSave(ref_)
		quote.value = pending.value = sources.value = null
		original.value = draft.value = null
		error.value = null
		// An action open on the last quote acts on that quote: it closes when you move to another.
		actionOpen.value = false
		action.value = actionQuote.value = null
		fetchQuote()
	},
	{ immediate: true },
)
</script>
