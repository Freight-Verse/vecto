<template>
	<!-- Kanban view (canvas board 13): a column per active Load Status over the list's search and filters. A move is a
	     status change: dropping a card opens the Change Status preview, and nothing changes until Confirm. Which
	     moves are allowed, and why others aren't, comes from the server for that load (ADR-0006). -->
	<div class="flex min-h-0 min-w-0 flex-1 flex-col bg-vecto-paper">
		<div
			class="flex h-8 shrink-0 items-center gap-2.5 border-b border-vecto-line bg-vecto-surface px-3 text-meta text-vecto-ink-secondary"
		>
			<span>
				{{ __("Columns from") }} <b class="font-semibold text-vecto-ink">{{ __("Status") }}</b> ·
				{{ __("same search and filters as the list") }} ·
				{{ __("moves follow the status category rules") }}
			</span>
			<span class="flex-1" />
			<span role="status" aria-live="polite">{{ note }}</span>
		</div>

		<div
			v-if="error"
			role="alert"
			class="m-6 flex items-center gap-3 rounded-4 bg-vecto-danger-tint px-4 py-3.5 text-vecto-danger-ink"
		>
			<span class="flex-1"
				><b>{{ __("Couldn't load the board.") }}</b> {{ error.errors[0]?.message }}</span
			>
			<Button :label="__('Retry')" @click="load()" />
		</div>
		<div v-else class="flex min-h-0 flex-1 gap-2 overflow-auto p-2.5">
			<section
				v-for="col in columns"
				:key="col.name"
				:aria-label="__(col.name)"
				class="flex w-[236px] shrink-0 flex-col rounded-4 border"
				:class="columnClass(col.name)"
				@dragover.prevent="over = col.name"
				@dragleave="over === col.name && (over = null)"
				@drop.prevent="drop(col.name)"
			>
				<div class="flex h-row shrink-0 items-center gap-1.5 px-2">
					<span class="size-2 shrink-0 rounded-full" :class="dot(col.color)" aria-hidden="true" />
					<span class="font-semibold">{{ __(col.name) }}</span>
					<span class="text-vecto-ink-muted">{{ counts[col.name]?.count ?? 0 }}</span>
					<span class="flex-1" />
					<span class="text-label text-vecto-ink-muted">{{
						formatMoneyParts(counts[col.name]?.by_currency, "total_sell", currency)
					}}</span>
				</div>
				<div class="flex min-h-0 flex-1 flex-col gap-1.5 overflow-auto px-1.5 pb-1.5">
					<template v-if="cards[col.name]?.loading && !cards[col.name]?.rows.length">
						<div v-for="i in 3" :key="i" class="h-[74px] animate-pulse rounded-3 bg-vecto-line" />
					</template>
					<div v-for="row in cards[col.name]?.rows ?? []" :key="row.name" class="group relative">
						<button
							type="button"
							draggable="true"
							class="block w-full cursor-grab rounded-3 border border-vecto-line bg-vecto-raised px-2.5 py-2 text-left"
							:class="[
								dragging?.name === row.name ? 'opacity-45' : '',
								activeKey === row.name ? 'shadow-active-row' : '',
							]"
							:aria-label="`${row.load_number}, ${lane(row)}, ${__(col.name)}`"
							:aria-current="activeKey === row.name || undefined"
							@dragstart="startDrag($event, row)"
							@dragend="endDrag"
							@click="emit('preview', row)"
						>
							<span class="flex justify-between gap-1.5">
								<span class="font-mono text-meta font-medium">{{ row.load_number }}</span>
								<span class="text-label text-vecto-ink-muted">{{
									formatDay(row.pickup_date)
								}}</span>
							</span>
							<span class="mt-0.75 block truncate">{{ lane(row) }}</span>
							<span
								class="mt-0.75 flex justify-between gap-1.5 text-meta text-vecto-ink-secondary"
							>
								<span class="truncate">{{
									row.assigned_carrier_title || __("No carrier yet")
								}}</span>
								<span class="tabular-nums">{{ money(row.total_sell ?? 0, row) }}</span>
							</span>
						</button>
						<!-- Keyboard and pointer alternative to dragging. -->
						<div
							class="absolute right-1 top-1 opacity-0 focus-within:opacity-100 group-hover:opacity-100"
						>
							<Dropdown :options="cardMenu(row)" placement="right">
								<Button
									variant="ghost"
									icon="lucide-more-horizontal"
									:aria-label="__('Actions for {0}', [row.load_number])"
									class="!size-6 bg-vecto-raised"
								/>
							</Dropdown>
						</div>
					</div>
					<p
						v-if="!cards[col.name]?.loading && !cards[col.name]?.rows.length"
						class="px-1 py-2 text-meta text-vecto-ink-muted"
					>
						{{ __("No loads") }}
					</p>
					<Button
						v-if="cards[col.name]?.cursor"
						variant="ghost"
						:label="__('Load More')"
						:loading="cards[col.name]?.loading"
						@click="loadColumn(col.name, true)"
					/>
				</div>
			</section>
		</div>

		<ChangeStatusDialog
			v-if="moveLoad"
			v-model:open="dialogOpen"
			:load="moveLoad"
			:initial-status="moveTo"
			@done="onMoved"
		/>
	</div>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue"
import { useRouter } from "vue-router"
import { Button, Dropdown, toast } from "frappe-ui"
import ChangeStatusDialog from "@/components/loads/ChangeStatusDialog.vue"
import { ApiError, get } from "@/api"
import { formatDay, formatMoney, formatMoneyParts, type CurrencyPart } from "@/list/format"
import { statusTone, TONE_DOT } from "@/list/tones"
import { useSession } from "@/stores/session"
import { __ } from "@/translate"
import type { LoadRow, LoadSummary, SearchResult, TransitionResult } from "@/types"

const props = defineProps<{
	searchArgs: Record<string, unknown> // the list's query and filters
	currency: string | null
	activeKey?: string | null
}>()
const emit = defineEmits<{ preview: [row: LoadRow]; moved: [load: string, toStatus: string] }>()

const PER_COLUMN = 40 // canvas: columns lazy-load beyond 40 cards

const session = useSession()
const router = useRouter()
// One column per active Load Status in sequence order; names and colours are data (ADR-0006).
const columns = computed(() =>
	session.statuses.filter((s) => s.is_active).sort((a, b) => (a.sequence ?? 0) - (b.sequence ?? 0)),
)

type Column = { rows: LoadRow[]; cursor: string | null; loading: boolean }
const cards = reactive<Record<string, Column>>({})
const counts = ref<Record<string, { count: number; by_currency: CurrencyPart[] }>>({})
const error = ref<ApiError | null>(null)
const note = ref("")

const money = (v: number, r: LoadRow) => formatMoney(v, r.currency || props.currency)
const lane = (r: LoadRow) => `${r.origin_title || "—"} → ${r.destination_title || "—"}`
const dot = (color: string | null) => TONE_DOT[statusTone(color)]

let run = 0
// quiet: a change elsewhere (brief 0031); the cards stay until each column's new cards arrive.
async function load(quiet = false) {
	const mine = ++run
	if (!quiet) {
		error.value = null
		for (const col of columns.value) cards[col.name] = { rows: [], cursor: null, loading: true }
	}
	try {
		const summary = await get<{ groups: { key: string; count: number; by_currency: CurrencyPart[] }[] }>(
			"vecto.api.load.summary",
			{ ...props.searchArgs, group_by: "status" },
		)
		if (mine !== run) return
		counts.value = Object.fromEntries(summary.groups.map((g) => [g.key, g]))
		await Promise.all(columns.value.map((col) => loadColumn(col.name, false, mine)))
	} catch (e) {
		if (mine === run && !quiet)
			error.value =
				e instanceof ApiError ? e : new ApiError([{ code: "LOAD_FAILED", message: String(e) }])
	}
}

async function loadColumn(status: string, more: boolean, mine = run) {
	const col = cards[status] ?? (cards[status] = { rows: [], cursor: null, loading: false })
	col.loading = true
	try {
		const page = await get<SearchResult>("vecto.api.load.search", {
			...props.searchArgs,
			status: [status],
			sort: [{ field: "pickup_date", dir: "asc" }],
			limit: PER_COLUMN,
			cursor: more ? col.cursor : undefined,
		})
		if (mine !== run) return
		col.rows = more ? [...col.rows, ...page.items] : page.items
		col.cursor = page.next_cursor
	} finally {
		col.loading = false
	}
}

// --- moving a card: a status change through the preview (board 36) -------------------------------------------
type MoveInfo = { load: LoadSummary; allowed: Set<string>; blocked: Map<string, string> }
const dragging = ref<LoadRow | null>(null)
const over = ref<string | null>(null)
const info = ref<MoveInfo | null>(null)
let pendingInfo: Promise<MoveInfo> | null = null

function fetchInfo(row: LoadRow): Promise<MoveInfo> {
	return get<LoadSummary>("vecto.api.load.get", { load: row.name }).then((load) => ({
		load,
		allowed: new Set(load.allowed_transitions.map((t) => t.status)),
		blocked: new Map(load.blocked_transitions.map((b) => [b.category, b.reason])),
	}))
}

function startDrag(event: DragEvent, row: LoadRow) {
	event.dataTransfer?.setData("text/plain", row.load_number)
	dragging.value = row
	info.value = null
	pendingInfo = fetchInfo(row)
	pendingInfo.then((i) => dragging.value?.name === row.name && (info.value = i)).catch(() => {})
}

function endDrag() {
	dragging.value = null
	over.value = null
}

// While dragging: allowed columns dashed, the hovered one tinted (red when the move isn't allowed).
function columnClass(status: string) {
	const d = dragging.value
	if (!d || d.status === status) return "border-vecto-line bg-vecto-surface"
	const ok = info.value?.allowed.has(status)
	if (over.value === status)
		return ok === false
			? "border-vecto-danger bg-vecto-danger-tint"
			: "border-vecto-line-strong bg-vecto-signal-tint"
	return ok
		? "border-dashed border-vecto-line-strong bg-vecto-surface"
		: "border-vecto-line bg-vecto-surface"
}

const moveLoad = ref<LoadSummary | null>(null)
const moveTo = ref<string | null>(null)
const dialogOpen = ref(false)

async function drop(status: string) {
	const row = dragging.value
	const wait = pendingInfo
	endDrag()
	if (!row || !wait || row.status === status) return
	let moveInfo: MoveInfo
	try {
		moveInfo = await wait
	} catch (e) {
		toast.error((e as ApiError).message)
		return
	}
	if (!moveInfo.allowed.has(status)) {
		const category = session.statuses.find((s) => s.name === status)?.category ?? ""
		const why = moveInfo.blocked.get(category) || __("This move isn't allowed now.")
		note.value = `${row.load_number}: ${why}`
		toast.error(__("{0} not moved. {1}", [row.load_number, why]))
		return
	}
	openDialog(moveInfo.load, status)
}

function openDialog(load: LoadSummary, status: string | null) {
	moveLoad.value = load
	moveTo.value = status
	dialogOpen.value = true
}

async function changeStatus(row: LoadRow) {
	try {
		openDialog((await fetchInfo(row)).load, null)
	} catch (e) {
		toast.error((e as ApiError).message)
	}
}

function onMoved(result: TransitionResult) {
	const number = moveLoad.value?.load_number || ""
	note.value = __("{0} moved to {1}", [number, __(result.to_status)])
	toast.success(note.value)
	if (moveLoad.value) emit("moved", moveLoad.value.name, result.to_status) // the page refreshes an open preview
	load()
}

function cardMenu(row: LoadRow) {
	return [
		{ label: __("Preview"), icon: "lucide-panel-right", onClick: () => emit("preview", row) },
		{
			label: __("Open Load"),
			icon: "lucide-maximize-2",
			onClick: () => router.push({ name: "load", params: { loadRef: row.load_number || row.name } }),
		},
		{ label: __("Change Status…"), icon: "lucide-arrow-right-left", onClick: () => changeStatus(row) },
	]
}

// Cards are keyed by status name: a renamed, added or removed column reloads the board.
watch(
	() => JSON.stringify([props.searchArgs, columns.value.map((c) => c.name)]),
	() => load(),
	{ immediate: true },
)
// A card being dragged holds a refresh until it is dropped.
defineExpose({ reload: load, busy: () => !!dragging.value })
</script>
