<template>
	<!-- List table (canvas boards 01, 10, 20; Main.dc.html `.dt`): sticky header, pinned columns, resize, sort.
	     Rows behave like links: ⌘/Ctrl/Shift/middle-click opens the record in a new tab, right-click shows a menu. -->
	<ContextMenu :options="contextOptions">
		<table
			class="border-separate border-spacing-0 text-shell"
			:style="{ width: `${tableWidth(columns)}px`, minWidth: '100%', tableLayout: 'fixed' }"
		>
			<thead>
				<tr>
					<th scope="col" :class="[TH, 'left-0 z-40 w-select cursor-default pl-2.5 pr-0']">
						<Checkbox
							:aria-label="__('Select All On This Page')"
							:model-value="allSelected"
							:indeterminate="someSelected && !allSelected"
							@update:model-value="emit('toggle-all')"
						/>
					</th>
					<th
						v-for="col in columns"
						:key="col.key"
						scope="col"
						:class="[
							TH,
							col.pinned ? 'z-30' : 'z-20',
							col.sortField ? 'cursor-pointer hover:text-vecto-ink' : '',
						]"
						:style="cellStyle(col)"
						:aria-sort="ariaSort(sorts, col.sortField)"
						:title="
							col.sortField ? `${col.label} · click to sort, shift-click to add` : col.label
						"
						@click="col.sortField && emit('sort', col.sortField, $event.shiftKey)"
					>
						<span class="inline-flex items-center gap-1">
							{{ col.label }}
							<span v-if="sortMark(col.sortField)" class="text-vecto-signal-text">{{
								sortMark(col.sortField)
							}}</span>
						</span>
						<span
							class="absolute inset-y-0 right-0 w-1.75 cursor-col-resize border-r border-vecto-line hover:border-r-2 hover:border-vecto-signal"
							aria-hidden="true"
							@pointerdown.stop.prevent="startResize(col.key, col.w, $event)"
							@click.stop
						/>
					</th>
					<th
						scope="col"
						:class="[
							TH,
							'right-0 z-40 w-10 cursor-default overflow-visible border-l border-vecto-line p-0 text-center',
						]"
					>
						<slot name="settings" />
					</th>
				</tr>
			</thead>
			<tbody v-if="loading">
				<tr v-for="i in 12" :key="i" :style="{ height: `${rowHeight}px` }" class="bg-vecto-raised">
					<td :class="[TD, 'sticky left-0 pl-2.5']">
						<div class="h-2.5 w-3 animate-pulse rounded-1 bg-vecto-line" />
					</td>
					<td v-for="col in columns" :key="col.key" :class="TD" :style="cellStyle(col)">
						<div
							class="h-2.5 animate-pulse rounded-1 bg-vecto-line"
							:style="{ width: `${40 + ((i * 7 + col.w) % 45)}%` }"
						/>
					</td>
					<td :class="[TD, 'sticky right-0']" />
				</tr>
			</tbody>
			<tbody v-else>
				<template v-for="segment in segments" :key="segment.label">
					<tr v-if="groupOf" class="bg-vecto-surface">
						<!-- No overflow clipping here: it would make the cell the sticky label's scroll container. -->
						<td
							:colspan="columns.length + 2"
							class="h-8 whitespace-nowrap border-b border-vecto-line p-0"
						>
							<span class="sticky left-0 inline-flex items-center gap-1.5 pl-2 font-semibold">
								<Button
									variant="ghost"
									size="xs"
									:icon="
										collapsed.has(segment.label)
											? 'lucide-chevron-right'
											: 'lucide-chevron-down'
									"
									:aria-label="
										collapsed.has(segment.label)
											? __('Expand {0}', [segment.label])
											: __('Collapse {0}', [segment.label])
									"
									:aria-expanded="!collapsed.has(segment.label)"
									@click="toggleGroup(segment.label)"
								/>
								{{ segment.label }}
								<span class="text-label font-normal text-vecto-ink-muted">{{
									segment.rows.length
								}}</span>
							</span>
						</td>
					</tr>
					<tr
						v-for="row in segment.rows"
						v-show="!collapsed.has(segment.label)"
						:key="rowKey(row)"
						tabindex="0"
						:aria-selected="selected.has(rowKey(row))"
						:style="{ height: `${rowHeight}px` }"
						class="cursor-pointer focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-vecto-signal"
						:aria-current="activeKey === rowKey(row) || undefined"
						:class="
							selected.has(rowKey(row))
								? 'bg-vecto-signal-tint'
								: activeKey === rowKey(row)
									? 'bg-vecto-hover'
									: 'bg-vecto-raised hover:bg-vecto-hover'
						"
						@click="onRowClick($event, row)"
						@auxclick="onRowClick($event, row)"
						@dblclick="emit('open-form', row)"
						@contextmenu="setContextRow(row)"
						@keydown="onRowKey($event, row)"
					>
						<td
							:class="[
								TD,
								'sticky left-0 z-10 w-select bg-inherit pl-2.5',
								activeKey === rowKey(row) ? 'shadow-active-row' : '',
							]"
							@click.stop
						>
							<Checkbox
								:aria-label="__('Select {0}', [rowLabel(row)])"
								:model-value="selected.has(rowKey(row))"
								@update:model-value="emit('toggle', row)"
							/>
						</td>
						<td
							v-for="col in columns"
							:key="col.key"
							:class="[TD, KIND[col.kind], col.pinned ? 'z-10 bg-inherit' : '']"
							:style="cellStyle(col)"
							:title="col.title?.(row) ?? String(col.value(row) ?? '')"
						>
							<ToneBadge
								v-if="col.kind === 'badge' && col.tone && col.value(row)"
								:label="String(col.value(row))"
								:tone="col.tone(row)"
							/>
							<StatusBadge
								v-else-if="col.kind === 'badge' && col.value(row)"
								:status="String(col.value(row))"
							/>
							<!-- The record number is a real link, so the browser's own link menu and ⌘-click work on it. -->
							<a
								v-else-if="col.kind === 'id' && rowHref"
								:href="rowHref(row)"
								class="text-vecto-ink hover:underline"
								@click.prevent.stop="onRowClick($event, row)"
								@auxclick.prevent.stop="onRowClick($event, row)"
							>
								{{ col.value(row) }}
							</a>
							<span v-else :class="isEmpty(col.value(row)) ? 'text-vecto-ink-muted' : ''">
								{{ isEmpty(col.value(row)) ? "—" : col.value(row) }}
							</span>
						</td>
						<td
							:class="[
								TD,
								'sticky right-0 z-10 w-10 overflow-visible border-l border-vecto-line bg-inherit p-0 text-center',
							]"
							@click.stop
						>
							<slot name="row-actions" :row="row" />
						</td>
					</tr>
				</template>
			</tbody>
		</table>
	</ContextMenu>
</template>

<script setup lang="ts" generic="Row">
import { __ } from "@/translate"
import { computed, ref, shallowRef } from "vue"
import { Button, Checkbox, ContextMenu } from "frappe-ui"
import { copyLink, openInNewTab, wantsNewTab } from "@/links"
import StatusBadge from "@/components/StatusBadge.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import {
	ariaSort,
	ROW_HEIGHT,
	tableWidth,
	type ColumnKind,
	type Density,
	type LaidOutColumn,
	type Sort,
} from "@/list/columns"

const props = defineProps<{
	columns: LaidOutColumn<Row>[]
	rows: Row[]
	rowKey: (row: Row) => string
	rowLabel: (row: Row) => string
	sorts: Sort[]
	density: Density
	selected: Set<string>
	loading?: boolean
	groupOf?: (row: Row) => string // rows arrive grouped (search `group_by`); a header row starts each group
	rowHref?: (row: Row) => string // the record's own page, for new tabs and Copy Link
	activeKey?: string | null // the row shown in the Record Preview
	rowMenu?: (row: Row) => { label: string; icon?: string; onClick: () => void }[] // more right-click items
}>()
const emit = defineEmits<{
	sort: [field: string, add: boolean]
	resize: [key: string, width: number]
	open: [row: Row]
	"open-form": [row: Row]
	toggle: [row: Row]
	"toggle-all": []
}>()

// Canvas `.dt th` / `.dt td`.
const TH =
	"sticky top-0 h-8 select-none overflow-hidden text-ellipsis whitespace-nowrap border-b border-vecto-line bg-vecto-surface px-2 py-0 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "overflow-hidden text-ellipsis whitespace-nowrap border-b border-vecto-line px-2 py-0"
const KIND: Record<ColumnKind, string> = {
	id: "font-medium", // canvas renders the load number in Inter 13/500 (its button resets `.mono`)
	badge: "",
	text: "",
	money: "text-right tabular-nums",
	num: "text-right tabular-nums",
	percent: "text-right tabular-nums",
	mono: "font-mono text-meta",
	muted: "text-vecto-ink-muted",
}

const rowHeight = computed(() => ROW_HEIGHT[props.density])
const collapsed = ref(new Set<string>())
const contextRow = shallowRef<Row | null>(null)
function setContextRow(row: Row) {
	contextRow.value = row
}

// Right-click menu for the row under the pointer (Frappe UI ContextMenu around the whole table).
const contextOptions = computed(() => {
	const row = contextRow.value
	if (!row) return []
	const href = props.rowHref?.(row)
	return [
		...(href
			? [
					{
						label: __("Open in New Tab"),
						icon: "lucide-external-link",
						onClick: () => openInNewTab(href),
					},
				]
			: []),
		...(props.rowMenu?.(row) ?? []),
		...(href ? [{ label: __("Copy Link"), icon: "lucide-link", onClick: () => copyLink(href) }] : []),
	]
})

function onRowClick(event: MouseEvent, row: Row) {
	if (event.button === 2) return
	const href = props.rowHref?.(row)
	if (href && wantsNewTab(event)) {
		event.preventDefault()
		openInNewTab(href)
	} else if (event.button === 0) {
		emit("open", row)
	}
}
const segments = computed(() => {
	if (!props.groupOf) return [{ label: "", rows: props.rows }]
	const out: { label: string; rows: Row[] }[] = []
	for (const row of props.rows) {
		const label = props.groupOf(row)
		if (out.at(-1)?.label === label) out.at(-1)!.rows.push(row)
		else out.push({ label, rows: [row] })
	}
	return out
})

function toggleGroup(label: string) {
	const next = new Set(collapsed.value)
	if (next.has(label)) next.delete(label)
	else next.add(label)
	collapsed.value = next
}
const allSelected = computed(
	() => props.rows.length > 0 && props.rows.every((r) => props.selected.has(props.rowKey(r))),
)
const someSelected = computed(() => props.rows.some((r) => props.selected.has(props.rowKey(r))))

function cellStyle(col: LaidOutColumn<Row>) {
	return {
		width: `${col.w}px`,
		maxWidth: `${col.w}px`,
		textAlign: col.align === "right" ? ("right" as const) : undefined,
		...(col.pinned
			? {
					position: "sticky" as const,
					left: `${col.left}px`,
					boxShadow: col.lastPinned ? "inset -1px 0 0 var(--v-line-strong)" : undefined,
				}
			: {}),
	}
}

function sortMark(field?: string) {
	const i = field ? props.sorts.findIndex((s) => s.field === field) : -1
	if (i < 0) return ""
	return (props.sorts[i].dir === "asc" ? "↑" : "↓") + (props.sorts.length > 1 ? String(i + 1) : "")
}

function isEmpty(value: unknown) {
	return value === null || value === undefined || value === "" || value === "—"
}

function startResize(key: string, width: number, event: PointerEvent) {
	const startX = event.clientX
	const target = event.currentTarget as HTMLElement
	target.setPointerCapture(event.pointerId)
	const move = (e: PointerEvent) => emit("resize", key, width + e.clientX - startX)
	const end = () => {
		target.removeEventListener("pointermove", move)
		target.removeEventListener("pointerup", end)
	}
	target.addEventListener("pointermove", move)
	target.addEventListener("pointerup", end)
}

function onRowKey(event: KeyboardEvent, row: Row) {
	const tr = event.currentTarget as HTMLElement
	if (event.key === "ArrowDown" || event.key === "ArrowUp") {
		event.preventDefault()
		const next = (
			event.key === "ArrowDown" ? tr.nextElementSibling : tr.previousElementSibling
		) as HTMLElement | null
		next?.focus()
	} else if (event.key === "p" || event.key === "P") {
		emit("open", row) // canvas: P toggles the Record Preview for the focused row
	} else if (event.key === "Enter") {
		emit("open-form", row)
	} else if (event.key === " ") {
		event.preventDefault()
		emit("toggle", row)
	}
}
</script>
