<template>
	<!-- Right rail (canvas board 11): totals, related records and activity, newest first. -->
	<aside
		:aria-label="__('Load Summary')"
		class="flex w-form-rail shrink-0 flex-col gap-3 text-shell"
		:class="
			overlay
				? 'absolute inset-y-0 right-0 z-30 overflow-auto border-l border-vecto-line bg-vecto-paper p-3.5 shadow-overlay'
				: 'py-3.5 pr-4'
		"
	>
		<section
			class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
			aria-labelledby="rail-totals"
		>
			<h2 id="rail-totals" class="mb-2 font-semibold">{{ __("Totals") }}</h2>
			<dl class="grid grid-cols-[1fr_auto] gap-y-1">
				<template v-for="row in totals" :key="row.label">
					<dt :class="row.strong ? 'font-medium' : 'text-vecto-ink-muted'">{{ row.label }}</dt>
					<dd class="text-right tabular-nums" :class="row.strong ? 'font-semibold' : ''">
						{{ row.value }}
						<MarginBandPill v-if="row.band" :band="row.band" />
					</dd>
				</template>
			</dl>
		</section>

		<section
			class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
			aria-labelledby="rail-related"
		>
			<h2 id="rail-related" class="mb-2 font-semibold">{{ __("Related") }}</h2>
			<div v-for="row in related" :key="row.label" class="flex justify-between gap-2 py-1">
				<span class="text-vecto-ink-muted">{{ row.label }}</span>
				<a
					v-if="row.href"
					:href="row.href"
					class="truncate text-vecto-signal-text hover:underline"
					@click="row.onClick && !wantsNewTab($event) && ($event.preventDefault(), row.onClick())"
				>
					{{ row.value }}
				</a>
				<span v-else class="truncate">{{ row.value }}</span>
			</div>
		</section>

		<section
			class="flex-1 rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
			aria-labelledby="rail-activity"
		>
			<!-- Live activity (board 193, brief 0031): entries by others arrive at the top, marked New until seen. -->
			<div class="mb-1.5 flex items-center gap-2">
				<h2 id="rail-activity" class="font-semibold">{{ __("Activity") }}</h2>
				<Tooltip v-if="fresh?.length" :text="newTip">
					<button
						type="button"
						class="h-5 rounded-full bg-vecto-info-tint px-1.5 text-meta font-medium text-vecto-info-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
						@click="seeNew"
					>
						{{ __("{0} New", [fresh.length]) }}
					</button>
				</Tooltip>
				<span class="flex-1" />
				<span v-if="fresh?.length" class="text-label text-vecto-ink-muted">{{ __("Live") }}</span>
			</div>
			<!-- Add a Comment: Enter posts it once (one idempotency key per comment). -->
			<form class="mb-1.5" @submit.prevent="postComment">
				<TextInput
					v-model="comment"
					:placeholder="__('Add a comment')"
					:aria-label="__('Add a Comment')"
					:disabled="posting"
				/>
				<span v-if="commentError" role="alert" class="text-meta text-vecto-danger-ink">{{
					commentError
				}}</span>
			</form>
			<p v-if="activity === null" class="text-meta text-vecto-ink-muted">{{ __("Loading…") }}</p>
			<p v-else-if="!activity.length" class="text-meta text-vecto-ink-muted">
				{{ __("No activity yet.") }}
			</p>
			<TransitionGroup
				v-else
				tag="ol"
				enter-active-class="motion-safe:transition motion-safe:duration-300"
				enter-from-class="motion-safe:-translate-y-1 motion-safe:opacity-0"
			>
				<li
					v-for="(event, i) in activity"
					:id="i === 0 ? 'activity-newest' : undefined"
					:key="eventKey(event)"
					class="-mx-1.5 grid grid-cols-[46px_1fr_auto] gap-2 rounded-1 px-1.5 py-1 text-meta"
					:class="isNew?.(event) && 'bg-vecto-surface shadow-[inset_2px_0_0_var(--v-info)]'"
					:title="event.at"
				>
					<span class="text-vecto-ink-muted">{{ formatShortTime(event.at) }}</span>
					<span class="min-w-0">{{ describe(event) }}</span>
					<span
						v-if="isNew?.(event)"
						class="self-start rounded-full bg-vecto-info-tint px-1.5 text-label font-medium text-vecto-info-ink"
						>{{ __("New") }}</span
					>
				</li>
			</TransitionGroup>
		</section>
	</aside>
</template>

<script setup lang="ts">
import { computed, ref } from "vue"
import MarginBandPill from "@/components/loads/MarginBandPill.vue"
import { TextInput, Tooltip } from "frappe-ui"
import { useRouter } from "vue-router"
import { wantsNewTab } from "@/links"
import { ApiError, post } from "@/api"
import { __ } from "@/translate"
import { formatMoney, formatPercent, formatShortTime } from "@/list/format"
import { eventKey } from "@/record/liveActivity"
import { changeLabel } from "@/record/liveActivity"
import type { ActivityEvent, LoadSummary } from "@/types"

const props = defineProps<{
	load: LoadSummary
	activity: ActivityEvent[] | null
	overlay?: boolean
	/** Entries by others that arrived while the page was open and aren't seen yet (board 193). */
	fresh?: ActivityEvent[]
	isNew?: (event: ActivityEvent) => boolean
}>()
const emit = defineEmits<{ "open-tenders": []; commented: []; seen: [] }>()

const newTip = computed(() => {
	const newest = props.fresh?.[0]
	if (!newest) return ""
	return __("Newest by {0}, {1} · Show and mark seen", [
		newest.by_title || newest.by || "",
		formatShortTime(newest.at),
	])
})

function seeNew() {
	document.getElementById("activity-newest")?.scrollIntoView({ block: "nearest" })
	emit("seen")
}

const comment = ref("")
const posting = ref(false)
const commentError = ref("")

async function postComment() {
	const text = comment.value.trim()
	if (!text || posting.value) return
	posting.value = true
	commentError.value = ""
	try {
		await post("vecto.api.load.add_comment", {
			load: props.load.name,
			text,
			dry_run: false,
			idempotency_key: globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`,
		})
		comment.value = ""
		emit("commented")
	} catch (e) {
		commentError.value = (e as ApiError).message
	} finally {
		posting.value = false
	}
}

const totals = computed(() => {
	const l = props.load
	const money = (v: number) => formatMoney(v, l.currency)
	return [
		{ label: __("Total Sell"), value: money(l.total_sell) },
		{ label: __("Total Buy"), value: l.total_buy ? money(l.total_buy) : "—" },
		{ label: __("Margin"), value: l.total_buy ? money(l.margin) : "—", strong: true },
		{
			label: __("Margin %"),
			value: l.total_buy ? formatPercent(l.margin_pct) : "—",
			band: l.total_buy ? l.margin_band : null,
		},
	]
})

const router = useRouter()
const related = computed(() => {
	const l = props.load
	const trip = l.trips[0]
	return [
		// The Customer Form in Vecto (brief 0021); a real link: ⌘/Ctrl-click and its menu open a new tab.
		{
			label: __("Customer"),
			value: l.shipper_title || "—",
			href: l.shipper ? `/vecto/customers/${l.shipper}` : undefined,
			onClick: () => router?.push({ name: "customer", params: { customerId: l.shipper } }),
		},
		{
			label: __("Tenders"),
			value: l.tenders.length ? String(l.tenders.length) : __("None"),
			href: l.tenders.length ? "#tenders" : undefined,
			onClick: () => emit("open-tenders"),
		},
		{
			label: __("Trip"),
			value: trip ? trip.trip_number : __("None"),
			href: trip ? `/app/trip/${trip.name}` : undefined,
		},
	]
})

function describe(event: ActivityEvent): string {
	const who = event.by_title || __("System")
	if (event.kind === "status") {
		return event.source
			? __("{0} set the status to {1} ({2})", [who, __(event.status), __(event.source)])
			: __("{0} set the status to {1}", [who, __(event.status)])
	}
	if (event.kind === "comment") return `${who}: ${event.text}`
	const labels = event.changes.map(changeLabel)
	if (event.changes.length === 1 && event.changes[0].event) return __("{0}: {1}", [who, labels[0]])
	if (event.changes.length === 1 && !event.changes[0].row) {
		const c = event.changes[0]
		return __("{0} changed {1}: {2} → {3}", [who, c.label, String(c.from || "—"), String(c.to || "—")])
	}
	return __("{0} changed {1}", [who, labels.join(", ")])
}
</script>
