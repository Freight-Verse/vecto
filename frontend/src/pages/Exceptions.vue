<template>
	<!-- Exceptions (brief 0042 part 3, boards 79, 80, 115): loads at risk, most urgent first. Left: the types with
	     their counts and whose they are; middle: the open exceptions by time left to act; right: the one picked, with
	     its facts, the slot Vecto AI's suggestions will fill, its timeline and the actions, each previewed first. -->
	<div class="flex h-full min-h-0 text-shell" data-part="vecto.exceptions">
		<nav
			:aria-label="__('Exception Filters')"
			class="flex w-sidebar shrink-0 flex-col gap-px overflow-y-auto border-r border-vecto-line bg-vecto-surface px-2 pb-2 pt-1"
			data-part="vecto.exceptions.filters"
		>
			<div
				class="mt-1.5 flex h-nav-head items-center px-2.25 text-label font-medium text-vecto-ink-muted"
			>
				{{ __("Open Exceptions") }}
			</div>
			<button
				v-for="row in [
					{ name: null, color: null, severity: undefined, count: allCount(page) },
					...typeRows(page),
				]"
				:key="row.name ?? '__all'"
				type="button"
				:aria-pressed="filters.type === row.name"
				:class="[NAV, filters.type === row.name ? NAV_ON : 'hover:bg-vecto-hover']"
				@click="setFilters({ type: row.name })"
			>
				<span
					class="size-1.5 shrink-0 rounded-full"
					:class="row.name ? TONE_DOT[tone(row.color, row.severity)] : 'bg-vecto-ink-muted'"
					aria-hidden="true"
				/>
				<span class="flex-1 truncate text-left">{{ row.name ?? __("All Open") }}</span>
				<span class="tabular-nums text-vecto-ink-muted">{{ row.count }}</span>
			</button>
			<div class="my-1.5 border-t border-vecto-line" />
			<button
				v-for="o in OWNERS"
				:key="o.value"
				type="button"
				:aria-pressed="filters.owner === o.value"
				:class="[NAV, filters.owner === o.value ? NAV_ON : 'hover:bg-vecto-hover']"
				@click="setFilters({ owner: o.value })"
			>
				{{ o.label }}
			</button>
			<p class="mt-auto px-2.25 pt-4 text-label text-vecto-ink-muted">
				{{
					__(
						"Exceptions come from tracking: stop times, check calls, tenders and PODs. Types and reason codes are set in Settings.",
					)
				}}
			</p>
		</nav>

		<section class="flex min-w-0 flex-1 flex-col bg-vecto-raised" :aria-label="__('Exceptions')">
			<div class="flex h-10 shrink-0 items-center gap-2 border-b border-vecto-line px-3.5">
				<h2 class="font-semibold">{{ filters.type ?? __("All Open") }} · {{ page?.total ?? 0 }}</h2>
				<span class="flex-1" />
				<span class="text-label text-vecto-ink-muted">{{
					__("Most urgent first · by time left to act")
				}}</span>
				<Button
					variant="ghost"
					:aria-label="__('Refresh')"
					:tooltip="__('Refresh')"
					:loading="loading"
					@click="load()"
				>
					<template #icon><VIcon name="refresh" :stroke-width="1.8" /></template>
				</Button>
			</div>
			<div class="min-h-0 flex-1 overflow-y-auto" data-part="vecto.exceptions.list">
				<div
					v-if="error && page"
					role="alert"
					class="m-3 flex items-center gap-3 rounded-4 border border-vecto-danger-tint bg-vecto-danger-tint px-3 py-2 text-vecto-danger-ink"
					data-part="vecto.exceptions.refresh_error"
				>
					<span class="flex-1">
						<b>{{ __("Couldn't refresh exceptions.") }}</b>
						{{ error.errors?.[0]?.message ?? error.message }}
						{{ __("This list may be out of date.") }}
					</span>
					<Button :label="__('Retry')" @click="load()" />
				</div>
				<div v-if="loading && !page" class="space-y-2 p-3.5" aria-busy="true">
					<div v-for="i in 4" :key="i" class="h-12 animate-pulse rounded-4 bg-vecto-line" />
				</div>
				<ErrorState v-else-if="error && !page" :error="error" class="m-6" @retry="load()" />
				<EmptyState
					v-else-if="page && !page.items.length"
					:title="__('No Open Exceptions')"
					:description="
						filters.type || filters.owner !== 'everyone'
							? __('Nothing open for this filter.')
							: __('Loads at risk show here as soon as Vecto sees them.')
					"
				/>
				<ul v-else-if="page" role="listbox" :aria-label="__('Open Exceptions')">
					<li
						v-for="item in page.items"
						:key="item.name"
						role="option"
						tabindex="0"
						:aria-selected="selected === item.name"
						class="relative flex cursor-pointer items-center gap-3 border-b border-vecto-line px-3.5 py-2.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-vecto-signal"
						:class="selected === item.name ? 'bg-vecto-hover' : 'hover:bg-vecto-hover'"
						:data-exception="item.exception_number"
						@click="select(item.name)"
						@keydown.enter.prevent="select(item.name)"
						@keydown.down.prevent="move(1)"
						@keydown.up.prevent="move(-1)"
					>
						<span
							v-if="selected === item.name"
							class="absolute bottom-0 left-0 top-0 w-0.75 bg-vecto-ink"
							aria-hidden="true"
						/>
						<span
							class="size-1.5 shrink-0 rounded-full"
							:class="TONE_DOT[tone(item.color, item.severity)]"
							:aria-label="item.severity"
						/>
						<span class="w-20 shrink-0 font-mono text-meta">{{
							item.load_number ?? item.exception_number
						}}</span>
						<span class="min-w-0 flex-1">
							<span class="block truncate">{{ item.title }}</span>
							<span class="block truncate text-label text-vecto-ink-muted">{{
								subline(item)
							}}</span>
						</span>
						<span
							class="w-32 shrink-0 text-meta"
							:class="
								actWithin(item, now).urgent
									? 'text-vecto-danger-ink'
									: 'text-vecto-ink-secondary'
							"
							>{{ actWithin(item, now).text }}</span
						>
						<span class="w-24 shrink-0 truncate text-meta text-vecto-ink-secondary">{{
							item.assigned_to_name || __("Unassigned")
						}}</span>
					</li>
				</ul>
				<div v-if="page?.has_more" class="flex justify-center py-3">
					<Button :label="__('Load More')" :loading="loading" @click="load(true)" />
				</div>
			</div>
		</section>

		<aside
			v-if="page?.items.length || resolving"
			class="flex w-[23rem] shrink-0 flex-col gap-3 overflow-y-auto border-l border-vecto-line bg-vecto-surface p-3.5"
			:aria-label="detail?.title ?? __('Exception')"
			data-part="vecto.exceptions.detail"
		>
			<ErrorState
				v-if="detailError"
				:error="detailError"
				@retry="selected && loadDetail(selected, true)"
			/>
			<div v-else-if="!detail || detail.name !== selected" class="space-y-2" aria-busy="true">
				<div class="h-6 animate-pulse rounded-4 bg-vecto-line" />
				<div class="h-24 animate-pulse rounded-4 bg-vecto-line" />
			</div>
			<template v-else>
				<div>
					<div class="flex items-center gap-2 text-label text-vecto-ink-muted">
						<ToneBadge
							:label="__(detail.severity)"
							:tone="SEVERITY_TONE[detail.severity] ?? 'neutral'"
						/>
						<span>{{ detail.exception_type }} · {{ detail.exception_number }}</span>
						<span v-if="detail.status === 'Snoozed'">· {{ actWithin(detail, now).text }}</span>
					</div>
					<h3 class="mt-1 text-base font-semibold">{{ detail.title }}</h3>
					<p v-if="subline(detail)" class="text-meta text-vecto-ink-secondary">
						{{ subline(detail) }}
					</p>
				</div>
				<dl class="grid grid-cols-2 gap-2" data-part="vecto.exceptions.facts">
					<div
						v-for="f in facts"
						:key="f.label"
						class="rounded-4 border border-vecto-line bg-vecto-raised px-2.5 py-1.5"
					>
						<dt class="text-label text-vecto-ink-muted">{{ f.label }}</dt>
						<dd class="truncate" :class="f.urgent ? 'text-vecto-danger-ink' : ''">
							{{ f.value }}
						</dd>
					</div>
				</dl>
				<!-- Vecto AI's suggested steps go here once Vecto AI exists (brief 0042): nothing is shown until then. -->
				<div data-slot="vecto.exceptions.suggestions" class="contents" />
				<section
					class="rounded-4 border border-vecto-line bg-vecto-raised px-3 py-2.5"
					data-part="vecto.exceptions.timeline"
				>
					<h4 class="mb-1.5 font-semibold">{{ __("Timeline") }}</h4>
					<ol class="space-y-1">
						<li v-for="(t, i) in detail.timeline" :key="i" class="flex gap-3">
							<span class="w-12 shrink-0 text-label tabular-nums text-vecto-ink-muted">{{
								formatShortTime(t.at, now)
							}}</span>
							<span class="min-w-0 flex-1">{{ t.text }}</span>
						</li>
					</ol>
				</section>

				<!-- Resolve with a reason (board 80). Emailing the customer is separate and optional. -->
				<section
					v-if="resolving"
					class="rounded-4 border border-vecto-line bg-vecto-raised px-3 py-2.5"
					data-part="vecto.exceptions.resolve"
				>
					<h4 class="mb-2 font-semibold">{{ __("Resolve") }}</h4>
					<div class="flex flex-col gap-2.5">
						<label class="flex flex-col gap-1">
							<span class="text-meta text-vecto-ink-muted">{{ __("Reason Code") }} *</span>
							<Select
								v-model="draft.reason"
								:options="
									resolveReasons(detail).map((r) => ({ label: r.name, value: r.name }))
								"
								:placeholder="__('Pick a reason')"
								:aria-label="__('Reason Code')"
							/>
						</label>
						<label class="flex flex-col gap-1">
							<span class="text-meta text-vecto-ink-muted">{{ __("Note") }}</span>
							<TextInput
								v-model="draft.note"
								:placeholder="__('Visible on the load timeline')"
								:aria-label="__('Note')"
							/>
						</label>
						<div v-if="detail.recipients.length" class="flex items-start gap-2.5">
							<Switch
								v-model="draft.email"
								:disabled="!detail.can_email"
								:aria-label="__('Also Email the Customer')"
							/>
							<div class="min-w-0 flex-1 text-meta">
								<span v-if="detail.recipients.length === 1" class="font-medium">{{
									recipientText(detail.recipients[0])
								}}</span>
								<template v-else>
									<span class="font-medium">{{ __("Also email") }}</span>
									<Select
										v-if="draft.email"
										v-model="draft.recipient"
										class="mt-1"
										:aria-label="__('Recipient')"
										:options="
											detail.recipients.map((r) => ({
												label: `${r.name} · ${r.email}`,
												value: r.key,
											}))
										"
									/>
								</template>
								<span class="block text-label text-vecto-ink-muted">{{
									detail.can_email
										? __("Sending is logged on the load; it doesn't resolve the cause.")
										: __("No outgoing email account is set up, so this can't be sent.")
								}}</span>
							</div>
						</div>
						<div class="flex justify-end gap-2">
							<Button :label="__('Cancel')" @click="resolving = false" />
							<Button
								variant="solid"
								:label="__('Resolve')"
								:disabled="!draft.reason"
								@click="run('resolve')"
							/>
						</div>
					</div>
				</section>

				<div
					v-if="detail.actions.length || detail.load_number"
					class="flex flex-wrap gap-2"
					data-part="vecto.exceptions.actions"
				>
					<Button
						v-if="detail.actions.includes('assign_to_me')"
						:label="__('Assign to Me')"
						:disabled="resolving"
						@click="run('assign')"
					/>
					<Button
						v-if="detail.actions.includes('snooze')"
						:label="__('Snooze 1 h')"
						:disabled="resolving"
						@click="run('snooze')"
					/>
					<Button
						v-if="detail.load_number"
						:label="__('Open Load')"
						:route="{ name: 'load', params: { loadRef: detail.load_number, tab: 'tracking' } }"
					/>
					<Button
						v-if="detail.actions.includes('resolve') && !resolving"
						variant="solid"
						:label="__('Resolve…')"
						@click="startResolve"
					/>
				</div>
				<p
					v-if="!detail.actions.length && detail.status !== 'Resolved'"
					class="text-label text-vecto-ink-muted"
				>
					{{ __("You can read this exception but not work it.") }}
				</p>
			</template>
		</aside>

		<WritePreviewDialog
			v-if="action && detail"
			v-model:open="dialog"
			:method="WRITE[action].method"
			:args="writeArgs"
			:title="WRITE[action].title(detail)"
			:confirm-label="WRITE[action].confirm"
			:label="(f: string) => LABELS[f] ?? f"
			:show="show"
			:pin="action === 'resolve' ? (p: WriteResult) => ({ confirm: p.confirm }) : undefined"
			@done="onDone"
		>
			<template v-if="action === 'resolve'" #preview="{ result }">
				<dl
					v-if="emailOf(result)"
					class="grid grid-cols-[5.5rem_1fr] gap-x-3 gap-y-1.5 rounded-4 border border-vecto-line px-3 py-2.5"
					data-part="vecto.exceptions.resolve.email"
				>
					<dt class="text-meta text-vecto-ink-muted">{{ __("To") }}</dt>
					<dd class="min-w-0 break-words">{{ emailOf(result)!.to }}</dd>
					<dt class="text-meta text-vecto-ink-muted">{{ __("Subject") }}</dt>
					<dd class="min-w-0 break-words">{{ emailOf(result)!.subject }}</dd>
					<dd
						class="col-span-2 mt-1 whitespace-pre-line rounded-3 bg-vecto-surface px-3 py-2 text-vecto-ink-secondary"
					>
						{{ emailOf(result)!.message }}
					</dd>
				</dl>
			</template>
		</WritePreviewDialog>
	</div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { Button, Select, Switch, TextInput, toast } from "frappe-ui"
import EmptyState from "@/components/EmptyState.vue"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import VIcon from "@/components/VIcon.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { get, type ApiError } from "@/api"
import { formatShortTime, formatStamp } from "@/list/format"
import { TONE_DOT } from "@/list/tones"
import {
	OWNERS,
	SEVERITY_TONE,
	actWithin,
	allCount,
	blankResolve,
	holdRefresh,
	keepSelection,
	resolveArgs,
	resolveReasons,
	searchArgs,
	subline,
	tone,
	typeRows,
	type ExceptionDetail,
	type ExceptionPage,
	type Filters,
	type Recipient,
	type ResolveDraft,
} from "@/modules/exceptions"
import { useLive } from "@/realtime"
import type { WriteResult } from "@/writeFlow"
import { __ } from "@/translate"

const NAV =
	"relative flex h-row w-full shrink-0 items-center gap-2 whitespace-nowrap rounded-3 px-2.25 text-vecto-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-vecto-signal max-lg:min-h-10"
const NAV_ON = "bg-vecto-raised shadow-inset-line"

type Action = "assign" | "snooze" | "resolve"
const WRITE: Record<Action, { method: string; title: (d: ExceptionDetail) => string; confirm: string }> = {
	assign: {
		method: "vecto.api.exception.assign",
		title: (d) => __("Assign {0} to Me", [d.exception_number]),
		confirm: __("Assign to Me"),
	},
	snooze: {
		method: "vecto.api.exception.snooze",
		title: (d) => __("Snooze {0} for 1 Hour", [d.exception_number]),
		confirm: __("Snooze 1 h"),
	},
	resolve: {
		method: "vecto.api.exception.resolve",
		title: (d) => __("Resolve {0}", [d.exception_number]),
		confirm: __("Resolve"),
	},
}
const LABELS: Record<string, string> = {
	status: __("Status"),
	assigned_to: __("Owner"),
	snoozed_until: __("Snoozed Until"),
	reason: __("Reason Code"),
	note: __("Note"),
	resolved_at: __("Resolved At"),
	resolved_by: __("Resolved By"),
}
const TIMES = new Set(["snoozed_until", "resolved_at"])
function show(field: string, value: unknown): string {
	if (value === null || value === undefined || value === "") return "—"
	if (TIMES.has(field)) return formatStamp(String(value))
	return String(value)
}
type Email = { to: string; subject: string; message: string }
// "Dana Whitfield (Brightline Home)", or just the shipper when the email goes to the shipper itself.
const recipientText = (r: Recipient) =>
	r.name === r.shipper ? __("Also email {0}", [r.name]) : __("Also email {0} ({1})", [r.name, r.shipper])
const emailOf = (r: WriteResult | null) => (r?.email as Email | undefined) ?? null

const filters = ref<Filters>({ type: null, owner: "everyone" })
const page = ref<ExceptionPage | null>(null)
const loading = ref(false)
const error = ref<ApiError | null>(null)
const selected = ref<string | null>(null)
const detail = ref<ExceptionDetail | null>(null)
const detailError = ref<ApiError | null>(null)
const resolving = ref(false)
const draft = ref<ResolveDraft>(blankResolve(null))
const action = ref<Action | null>(null)
const dialog = ref(false)
const now = ref(new Date())
const clock = window.setInterval(() => (now.value = new Date()), 30_000)
onBeforeUnmount(() => window.clearInterval(clock))

const facts = computed(() => {
	const d = detail.value
	if (!d) return []
	const act = actWithin(d, now.value)
	return [
		{ label: __("Load"), value: d.load_number ?? "—", urgent: false },
		{ label: __("Owner"), value: d.assigned_to_name || __("Unassigned"), urgent: false },
		{ label: __("Customer"), value: d.shipper_name ?? "—", urgent: false },
		{ label: __("Act Within"), value: act.short, urgent: act.urgent },
	]
})

// Only the latest list read lands: a slow earlier one (another filter, a live refresh) can't replace it.
let ticket = 0
const held = () => holdRefresh({ resolving: resolving.value, draft: draft.value, dialog: dialog.value })
// Pages loaded with Load More: a refresh reads as many again, so the list on screen doesn't shrink.
let pages = 1
async function load(more = false) {
	const mine = ++ticket
	const asked = JSON.stringify(filters.value)
	loading.value = true
	try {
		let got: ExceptionPage
		if (more && page.value?.next_cursor) {
			const next = await get<ExceptionPage>(
				"vecto.api.exception.search",
				searchArgs(filters.value, page.value.next_cursor),
			)
			got = { ...next, items: [...page.value.items, ...next.items] }
		} else {
			got = await get<ExceptionPage>("vecto.api.exception.search", searchArgs(filters.value))
			for (let i = 1; i < pages && got.next_cursor; i++) {
				const next = await get<ExceptionPage>(
					"vecto.api.exception.search",
					searchArgs(filters.value, got.next_cursor),
				)
				got = { ...next, items: [...got.items, ...next.items] }
			}
		}
		if (mine !== ticket || asked !== JSON.stringify(filters.value)) return
		if (more) pages += 1
		page.value = got
		error.value = null
		// A resolve in progress keeps its exception, even if the refreshed list no longer shows it.
		if (held()) return
		const keep = keepSelection(got, selected.value)
		if (keep !== selected.value) select(keep)
		else if (keep) loadDetail(keep)
	} catch (e) {
		if (mine === ticket) error.value = e as ApiError
	} finally {
		if (mine === ticket) loading.value = false
	}
}

// The detail follows the selection: an answer for one picked before is dropped.
let detailTicket = 0
async function loadDetail(name: string, force = false) {
	if (!force && held()) return
	const mine = ++detailTicket
	try {
		const got = await get<ExceptionDetail>("vecto.api.exception.get", { exception: name })
		// Dropped if another was picked, or the person started resolving while it was on its way.
		if (mine !== detailTicket || selected.value !== name || (!force && held())) return
		detail.value = got
		detailError.value = null
	} catch (e) {
		// A background read that fails after the person started resolving leaves the form alone.
		if (mine === detailTicket && selected.value === name && (force || !held()))
			detailError.value = e as ApiError
	}
}

function select(name: string | null) {
	if (name === selected.value && detail.value?.name === name) return
	selected.value = name
	resolving.value = false
	draft.value = blankResolve(null)
	detail.value = null
	detailError.value = null
	if (name) loadDetail(name)
}

function move(step: number) {
	const items = page.value?.items ?? []
	const i = items.findIndex((x) => x.name === selected.value)
	const next = items[Math.min(items.length - 1, Math.max(0, i + step))]
	if (next) {
		select(next.name)
		document.querySelector<HTMLElement>(`[data-exception="${next.exception_number}"]`)?.focus()
	}
}

function setFilters(change: Partial<Filters>) {
	filters.value = { ...filters.value, ...change }
}
watch(
	filters,
	() => {
		// Another filter is another list: the old one (and a resolve on it) goes, so nothing shown belongs to
		// filters that are no longer picked, even if the new read fails.
		pages = 1
		page.value = null
		select(null)
		load()
	},
	{ deep: true },
)

function startResolve() {
	draft.value = blankResolve(detail.value)
	resolving.value = true
}

const writeArgs = computed<Record<string, unknown>>(() => {
	const d = detail.value
	if (!d || !action.value) return {}
	if (action.value === "resolve") return resolveArgs(d, draft.value)
	if (action.value === "snooze") return { exception: d.name, minutes: 60, modified: d.modified }
	return { exception: d.name, modified: d.modified }
})

function run(a: Action) {
	action.value = a
	dialog.value = true
}

function onDone(result: WriteResult) {
	const done = action.value
	dialog.value = false
	action.value = null
	resolving.value = false
	draft.value = blankResolve(null)
	toast.success(
		done === "resolve"
			? __("Exception resolved")
			: done === "snooze"
				? __("Snoozed for 1 hour")
				: __("Assigned to you"),
	)
	// Frappe leaves out addresses it won't mail (unsubscribed, blocked): the exception is resolved, the email isn't.
	const skipped = (result.emails_not_sent_to as string[] | undefined) ?? []
	if (skipped.length) toast.warning(__("The email wasn't sent to {0}.", [skipped.join(", ")]))
	// The picked one reads again either way, so a failed list refresh can't leave it on a stale version.
	if (selected.value) loadDetail(selected.value, true)
	load()
}

onMounted(() => load())
useLive(
	() => load(),
	() => ({
		doctypes: ["Load Exception"],
		busy: () => holdRefresh({ resolving: resolving.value, draft: draft.value, dialog: dialog.value }),
	}),
)
</script>
