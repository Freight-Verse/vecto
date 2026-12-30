<template>
	<!-- Intake (brief 0046 part 3, board 31): incoming email and uploads. Left: the inbox (All, Open, Done) and Upload;
	     middle: the document (a PDF or image, else the email text); right: what Vecto AI found, the record Vecto
	     matched and why, and the actions, each previewed first. Nothing is filed without Confirm. -->
	<div class="flex h-full min-h-0 text-shell" data-part="vecto.intake">
		<section
			class="flex w-80 shrink-0 flex-col border-r border-vecto-line bg-vecto-raised"
			:aria-label="__('Incoming')"
			data-part="vecto.intake.inbox"
		>
			<div class="flex h-10 shrink-0 items-center gap-2 border-b border-vecto-line px-3">
				<h2 class="font-semibold">{{ __("Incoming") }}</h2>
				<span class="flex-1" />
				<Button
					variant="ghost"
					:aria-label="__('Refresh')"
					:tooltip="__('Refresh')"
					:loading="loading"
					@click="refreshNow"
				>
					<template #icon><VIcon name="refresh" :stroke-width="1.8" /></template>
				</Button>
				<FileUploader
					v-if="page?.can_work"
					:private="true"
					@success="onUploaded"
					@failure="onUploadFailed"
				>
					<template #default="{ openFileSelector, uploading, progress }">
						<Button
							:label="uploading ? __('Uploading {0}%', [progress]) : __('Upload')"
							:loading="uploading"
							@click="openFileSelector()"
						/>
					</template>
				</FileUploader>
			</div>
			<div class="flex shrink-0 items-center gap-2 border-b border-vecto-line px-3 py-2">
				<TabButtons v-model="view" :options="VIEWS" :aria-label="__('Show')" />
			</div>
			<div class="min-h-0 flex-1 overflow-y-auto" data-part="vecto.intake.list">
				<div
					v-if="error && page"
					role="alert"
					class="m-3 rounded-4 border border-vecto-danger-tint bg-vecto-danger-tint px-3 py-2 text-vecto-danger-ink"
				>
					<b>{{ __("Couldn't refresh Intake.") }}</b>
					{{ error.errors?.[0]?.message ?? error.message }}
					<Button class="mt-1.5" :label="__('Retry')" @click="load()" />
				</div>
				<div v-if="loading && !page" class="space-y-2 p-3" aria-busy="true">
					<div v-for="i in 4" :key="i" class="h-16 animate-pulse rounded-4 bg-vecto-line" />
				</div>
				<ErrorState v-else-if="error && !page" :error="error" class="m-4" @retry="load()" />
				<EmptyState
					v-else-if="page && !page.items.length"
					:title="view === 'done' ? __('Nothing Filed Yet') : __('Nothing Incoming')"
					:text="
						view === 'done'
							? __('Items you confirm or mark Not Needed show here.')
							: __('Email to an Intake mailbox and uploads show here.')
					"
				/>
				<ul v-else-if="page" role="listbox" :aria-label="__('Incoming')">
					<li
						v-for="item in page.items"
						:key="item.name"
						role="option"
						tabindex="0"
						:aria-selected="selected === item.name"
						:data-intake="item.name"
						class="cursor-pointer border-b border-vecto-line px-3 py-2.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-vecto-signal"
						:class="
							selected === item.name
								? 'bg-vecto-hover shadow-inset-line'
								: 'hover:bg-vecto-hover'
						"
						@click="select(item.name)"
						@keydown.enter.prevent="select(item.name)"
						@keydown.down.prevent="move(1)"
						@keydown.up.prevent="move(-1)"
					>
						<div class="flex items-baseline gap-2">
							<span class="min-w-0 flex-1 truncate">{{
								item.source === "Upload"
									? __("Uploaded by {0}", [item.from_address ?? ""])
									: item.from_address
							}}</span>
							<span class="shrink-0 text-label tabular-nums text-vecto-ink-muted">{{
								formatShortTime(item.received_at, now)
							}}</span>
						</div>
						<div class="truncate text-vecto-ink-secondary">
							{{ item.subject || __("No Subject") }}
						</div>
						<div class="mt-1 flex flex-wrap gap-1.5">
							<span
								class="rounded-2 border border-vecto-line px-1.5 text-label text-vecto-ink-secondary"
								>{{ typeLabel(item.document_type) }}</span
							>
							<ToneBadge :label="__(item.state)" :tone="STATE_TONE[item.state]" />
						</div>
					</li>
				</ul>
				<div v-if="page?.next_cursor" class="flex justify-center py-3">
					<Button :label="__('Load More')" :loading="loading" @click="load(true)" />
				</div>
			</div>
		</section>

		<section
			class="flex min-w-0 flex-1 flex-col bg-vecto-surface"
			:aria-label="detail?.subject ?? __('Document')"
			data-part="vecto.intake.document"
		>
			<template v-if="detail && detail.name === selected">
				<div class="shrink-0 border-b border-vecto-line bg-vecto-raised px-4 py-2.5">
					<h2 class="truncate font-semibold">{{ detail.subject || __("No Subject") }}</h2>
					<p class="truncate text-meta text-vecto-ink-muted">
						{{
							[
								detail.source === "Upload"
									? __("Uploaded by {0}", [detail.from_address ?? ""])
									: __("From {0}", [detail.from_address ?? ""]),
								formatShortTime(detail.received_at, now),
								fileSummary(detail.files),
							].join(" · ")
						}}
					</p>
					<div v-if="tabs.length > 1" class="mt-2">
						<TabButtons v-model="tab" :options="tabs" :aria-label="__('Document')" />
					</div>
				</div>
				<div class="min-h-0 flex-1 overflow-auto p-4" data-part="vecto.intake.viewer">
					<template v-if="shownFile">
						<iframe
							v-if="fileKind(shownFile) === 'pdf'"
							:src="`${shownFile.url}#view=FitH`"
							:title="shownFile.file_name"
							class="h-full min-h-[32rem] w-full rounded-4 border border-vecto-line bg-white"
						/>
						<img
							v-else-if="fileKind(shownFile) === 'image'"
							:src="shownFile.url"
							:alt="shownFile.file_name"
							class="mx-auto max-h-full max-w-full rounded-4 border border-vecto-line"
						/>
						<div v-else class="flex flex-col items-center gap-2 pt-16 text-vecto-ink-muted">
							<span>{{ __("No preview for this file.") }}</span>
							<a
								:href="shownFile.url"
								target="_blank"
								rel="noopener"
								class="text-vecto-ink underline"
								>{{ __("Open {0}", [shownFile.file_name]) }}</a
							>
						</div>
					</template>
					<div
						v-else
						class="mx-auto max-w-3xl whitespace-pre-wrap break-words rounded-4 border border-vecto-line bg-vecto-raised px-5 py-4"
					>
						{{ detail.body || __("This email has no text.") }}
					</div>
				</div>
			</template>
			<div v-else-if="selected && !detailError" class="space-y-3 p-4" aria-busy="true">
				<div class="h-6 w-1/2 animate-pulse rounded-4 bg-vecto-line" />
				<div class="h-96 animate-pulse rounded-4 bg-vecto-line" />
			</div>
		</section>

		<aside
			v-if="selected"
			class="flex w-[22rem] shrink-0 flex-col gap-3 overflow-y-auto border-l border-vecto-line bg-vecto-raised p-3.5"
			:aria-label="__('What Vecto AI Found')"
			data-part="vecto.intake.found"
		>
			<ErrorState
				v-if="detailError"
				:error="detailError"
				@retry="selected && loadDetail(selected, true)"
			/>
			<div v-else-if="!detail || detail.name !== selected" class="space-y-2" aria-busy="true">
				<div class="h-6 animate-pulse rounded-4 bg-vecto-line" />
				<div class="h-40 animate-pulse rounded-4 bg-vecto-line" />
			</div>
			<template v-else>
				<div class="flex items-center gap-2">
					<VectoSparkle :size="13" />
					<h3 class="flex-1 font-semibold">{{ __("What Vecto AI Found") }}</h3>
					<span class="text-label text-vecto-ink-muted">{{ typeLabel(detail.document_type) }}</span>
				</div>

				<p
					v-if="!detail.reading && !detail.fields.length && !closed"
					class="rounded-4 border border-vecto-line bg-vecto-surface px-3 py-2 text-meta text-vecto-ink-secondary"
					data-part="vecto.intake.reading_off"
				>
					{{
						__(
							"Vecto AI isn't reading documents, so nothing was read. Pick what this is and fill in the fields yourself.",
						)
					}}
				</p>
				<p
					v-if="detail.read_error"
					role="alert"
					class="rounded-4 border border-vecto-warning-tint bg-vecto-warning-tint px-3 py-2 text-meta text-vecto-warning-ink"
				>
					{{ detail.read_error }}
				</p>
				<p v-if="detail.summary" class="text-meta text-vecto-ink-secondary">{{ detail.summary }}</p>

				<label v-if="canWork" class="flex items-center gap-2">
					<span class="w-24 shrink-0 text-meta text-vecto-ink-muted">{{ __("This Is") }}</span>
					<Select
						class="flex-1"
						:model-value="detail.document_type ?? undefined"
						:options="DOCUMENT_TYPES.map((t) => ({ label: typeLabel(t), value: t }))"
						:placeholder="__('Pick a type')"
						:aria-label="__('Document Type')"
						:disabled="editing"
						@update:model-value="(t) => t && changeType(t as DocumentType)"
					/>
				</label>

				<dl v-if="rows.length" class="flex flex-col" data-part="vecto.intake.fields">
					<div
						v-for="f in rows"
						:key="f.key"
						class="flex min-h-7 items-center gap-2 border-b border-vecto-line py-0.5 last:border-b-0"
					>
						<dt class="w-28 shrink-0 text-meta text-vecto-ink-muted">{{ f.label ?? f.key }}</dt>
						<dd class="min-w-0 flex-1">
							<TextInput
								v-if="editing"
								v-model="draft[f.key]"
								class="py-0"
								:aria-label="f.label ?? f.key"
							/>
							<span v-else class="block truncate" :title="f.source || undefined">{{
								f.value || "—"
							}}</span>
						</dd>
						<ToneBadge
							v-if="!editing && f.value && f.confidence"
							:label="__(f.confidence)"
							:tone="CONFIDENCE_TONE[f.confidence]"
						/>
					</div>
				</dl>
				<p v-if="detail.read_truncated" class="text-label text-vecto-ink-muted">
					{{ __("The email was long: Vecto AI read only its start.") }}
				</p>

				<section
					class="rounded-4 border border-vecto-line bg-vecto-surface px-3 py-2"
					data-part="vecto.intake.match"
				>
					<p v-if="detail.result" class="text-meta">
						{{ __("Filed on") }}
						<RouterLink
							v-if="detail.result.url"
							:to="detail.result.url.replace(/^\/vecto/, '')"
							class="font-medium underline"
							>{{ detail.result.title }}</RouterLink
						>
						<span v-else>{{ detail.result.title ?? __("a record you can't open") }}</span>
					</p>
					<template v-else-if="detail.match">
						<p class="text-meta" data-part="vecto.intake.match_record">
							{{ __("Matched to") }}
							<RouterLink
								v-if="detail.match.url"
								:to="detail.match.url.replace(/^\/vecto/, '')"
								class="font-medium underline"
								>{{ detail.match.title }}</RouterLink
							>
							<span v-else>{{ detail.match.title ?? __("a record you can't open") }}</span>
						</p>
						<p v-if="detail.match_reason" class="mt-0.5 text-meta text-vecto-ink-secondary">
							{{ detail.match_reason }}
						</p>
					</template>
					<p v-else class="text-meta text-vecto-ink-muted">
						{{
							target ? __("No match yet: pick the record it goes on.") : __("Nothing to match.")
						}}
					</p>
					<button
						v-if="canWork && target && detail.match?.name && !picking && !editing"
						type="button"
						class="mt-1 text-meta text-vecto-ink-secondary underline"
						@click="picking = true"
					>
						{{ changeLabel(detail.document_type) }}
					</button>
					<div
						v-if="canWork && target && !editing && (picking || !detail.match?.name)"
						class="mt-2 flex items-center gap-2"
					>
						<LinkValue
							class="flex-1"
							:label="targetLabel(detail.document_type)"
							:doctype="target"
							:title-field="TARGET_TITLE[target]"
							:model-value="pick"
							:title="pickTitle"
							@update:model-value="
								(v: string, t: string) => {
									pick = v
									pickTitle = t
								}
							"
						/>
						<Button
							:label="__('Match')"
							:disabled="!pick || pick === detail.match?.name"
							@click="run('match')"
						/>
					</div>
				</section>

				<!-- Vecto AI's own suggestions go here once the chat exists (brief 0046): nothing is shown until then. -->
				<div data-slot="vecto.intake.suggestions" class="contents" />

				<div v-if="canWork" class="flex flex-wrap justify-end gap-2" data-part="vecto.intake.actions">
					<template v-if="editing">
						<Button :label="__('Cancel')" @click="stopEdit" />
						<Button
							variant="solid"
							:label="__('Save')"
							:disabled="!edits.length"
							@click="run('edit')"
						/>
					</template>
					<template v-else>
						<Button
							v-if="detail.match?.name"
							:label="notThisLabel(detail.document_type)"
							@click="run('decline')"
						/>
						<Button v-if="rows.length" :label="__('Edit')" @click="startEdit" />
						<Dropdown :options="moreOptions">
							<Button :aria-label="__('More Actions')" :tooltip="__('More Actions')">
								<template #icon><VIcon name="more" :stroke-width="1.8" /></template>
							</Button>
						</Dropdown>
						<Button
							variant="solid"
							:label="confirmLabel(detail.document_type)"
							:disabled="!!blocker"
							:tooltip="blocker ?? undefined"
							@click="run('confirm')"
						/>
					</template>
				</div>
				<p v-if="!editing && canWork && blocker" class="text-right text-label text-vecto-ink-muted">
					{{ blocker }}
				</p>
				<p v-if="!detail.can_work && !closed" class="text-label text-vecto-ink-muted">
					{{ __("You can read Intake but not file it.") }}
				</p>
				<p v-if="closed && detail.done_at" class="text-label text-vecto-ink-muted">
					{{
						__("{0} by {1}, {2}.", [
							__(detail.state),
							detail.done_by ?? "—",
							formatStamp(detail.done_at),
						])
					}}
				</p>
			</template>
		</aside>

		<WritePreviewDialog
			v-if="action"
			v-model:open="dialog"
			:method="WRITE[action].method"
			:args="writeArgs"
			:title="WRITE[action].title()"
			:confirm-label="WRITE[action].confirm()"
			:label="fieldLabel"
			:show="show"
			@done="onDone"
		>
			<template v-if="action === 'confirm' && detail?.document_type === 'Carrier Packet'" #default>
				<p class="text-meta text-vecto-ink-secondary">
					{{
						__("Each file becomes a document on the carrier, for review. Pick what each one is.")
					}}
				</p>
				<div
					v-for="row in packet"
					:key="row.file"
					class="grid grid-cols-[1fr_12rem_9rem] items-center gap-2"
					data-part="vecto.intake.packet"
				>
					<span class="truncate">{{ row.file_name }}</span>
					<LinkValue
						:label="__('Document Type')"
						doctype="Carrier Document Type"
						title-field="document_type_name"
						:filters="{ is_active: 1 }"
						:model-value="row.document_type"
						@update:model-value="(v: string) => (row.document_type = v)"
					/>
					<DatePicker v-model="row.expiry_date" :placeholder="__('Expires')" />
				</div>
			</template>
			<template v-else-if="action === 'confirm' && detail?.document_type === 'Quote Request'" #default>
				<p class="text-meta text-vecto-ink-secondary">
					{{
						__(
							"A draft quote for {0}, from what was read. Pick its origin and destination; the rest you can change on the quote.",
							[detail?.match?.title ?? __("the customer")],
						)
					}}
				</p>
				<div class="grid grid-cols-2 gap-3" data-part="vecto.intake.quote_places">
					<label class="flex flex-col gap-1">
						<span class="text-meta text-vecto-ink-muted">{{ __("Origin") }} *</span>
						<LinkValue
							:label="__('Origin')"
							doctype="TMS Location"
							title-field="location_name"
							:model-value="places.origin"
							@update:model-value="(v: string) => (places.origin = v)"
						/>
						<span class="text-label text-vecto-ink-muted">{{ fieldText("origin") }}</span>
					</label>
					<label class="flex flex-col gap-1">
						<span class="text-meta text-vecto-ink-muted">{{ __("Destination") }} *</span>
						<LinkValue
							:label="__('Destination')"
							doctype="TMS Location"
							title-field="location_name"
							:model-value="places.destination"
							@update:model-value="(v: string) => (places.destination = v)"
						/>
						<span class="text-label text-vecto-ink-muted">{{ fieldText("destination") }}</span>
					</label>
				</div>
			</template>
			<template #preview="{ result }">
				<ul
					v-if="notes(result).length"
					class="list-disc space-y-1 pl-5 text-meta text-vecto-ink-secondary"
					data-part="vecto.intake.preview_notes"
				>
					<li v-for="(n, i) in notes(result)" :key="i">{{ n }}</li>
				</ul>
			</template>
		</WritePreviewDialog>
	</div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { Button, DatePicker, Dropdown, FileUploader, Select, TabButtons, TextInput, toast } from "frappe-ui"
import EmptyState from "@/components/EmptyState.vue"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import VectoSparkle from "@/components/VectoSparkle.vue"
import VIcon from "@/components/VIcon.vue"
import LinkValue from "@/components/list/LinkValue.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { get, type ApiError } from "@/api"
import { formatShortTime, formatStamp } from "@/list/format"
import {
	CONFIDENCE_TONE,
	DOCUMENT_TYPES,
	MATCH_TARGET,
	STATE_TONE,
	TARGET_TITLE,
	VIEWS,
	changeLabel,
	changedFields,
	confirmBlocker,
	confirmLabel,
	confirmValues,
	draftFrom,
	fieldRows,
	fileKind,
	fileSummary,
	holdRefresh,
	isClosed,
	keepSelection,
	notThisLabel,
	packetRows,
	searchArgs,
	targetLabel,
	typeLabel,
	type DocumentType,
	type IntakeDetail,
	type IntakePage,
	type IntakeView,
	type PacketRow,
	type QuotePlaces,
} from "@/modules/intake"
import { useLive } from "@/realtime"
import type { PreviewChange, WriteResult } from "@/writeFlow"
import { __ } from "@/translate"

type Action = "upload" | "type" | "edit" | "match" | "decline" | "read_again" | "dismiss" | "confirm"
const subject = () => detail.value?.subject || __("this item")
const WRITE: Record<Action, { method: string; title: () => string; confirm: () => string }> = {
	upload: {
		method: "vecto.api.intake.upload",
		title: () => __("Add {0} to Intake", [uploaded.value?.file_name ?? ""]),
		confirm: () => __("Add to Intake"),
	},
	type: {
		method: "vecto.api.intake.edit",
		title: () => __("Mark {0} as {1}", [subject(), typeLabel(newType.value)]),
		confirm: () => __("Save"),
	},
	edit: {
		method: "vecto.api.intake.edit",
		title: () => __("Correct {0}", [subject()]),
		confirm: () => __("Save"),
	},
	match: {
		method: "vecto.api.intake.match",
		title: () => __("Match {0}", [subject()]),
		confirm: () => __("Match"),
	},
	decline: {
		method: "vecto.api.intake.match",
		title: () => notThisLabel(detail.value?.document_type ?? null),
		confirm: () => notThisLabel(detail.value?.document_type ?? null),
	},
	read_again: {
		method: "vecto.api.intake.read_again",
		title: () => __("Read {0} Again", [subject()]),
		confirm: () => __("Read Again"),
	},
	dismiss: {
		method: "vecto.api.intake.dismiss",
		title: () => __("Mark {0} Not Needed", [subject()]),
		confirm: () => __("Not Needed"),
	},
	confirm: {
		method: "vecto.api.intake.confirm",
		title: () => __("{0}: {1}", [confirmLabel(detail.value?.document_type ?? null), subject()]),
		confirm: () => confirmLabel(detail.value?.document_type ?? null),
	},
}
const LABELS: Record<string, string> = {
	document_type: __("Type"),
	state: __("State"),
	match_name: __("Record"),
	match_reason: __("Why"),
	result_name: __("Filed On"),
	done_by: __("Done By"),
	done_at: __("Done At"),
	// What Confirm changes on the record it files on.
	pod_received: __("POD Received"),
	pod_received_on: __("POD Received On"),
	pod_received_by: __("POD Received By"),
}
const TIMES = new Set(["done_at", "pod_received_on"])
function fieldLabel(field: string, change: PreviewChange): string {
	if (field.startsWith("fields.")) {
		const key = field.slice(7)
		const all = Object.values(detail.value?.type_fields ?? {}).flat()
		return all.find((k) => k.key === key)?.label ?? key
	}
	const label = LABELS[field] ?? field
	// A change on the filed record names it: "L-10224 · POD Received".
	if (change.doctype !== "Intake Item" && detail.value?.match?.title)
		return `${detail.value.match.title} · ${label}`
	return label
}
function show(field: string, value: unknown): string {
	if (value === null || value === undefined || value === "") return "—"
	if (TIMES.has(field)) return formatStamp(String(value))
	if (field === "pod_received") return Number(value) ? __("Yes") : __("No")
	if (field === "document_type") return typeLabel(value as DocumentType)
	return String(value)
}
// What the email said, under each picker: "Read: Dallas, TX".
const fieldText = (key: string) => {
	const value = detail.value?.fields.find((f) => f.key === key)?.value
	return value ? __("Read: {0}", [value]) : ""
}
const notes = (r: WriteResult | null) =>
	((r?.preview as { notifications?: string[] } | null | undefined)?.notifications ?? []) as string[]

const view = ref<IntakeView>("all")
const page = ref<IntakePage | null>(null)
const loading = ref(false)
const error = ref<ApiError | null>(null)
const selected = ref<string | null>(null)
const detail = ref<IntakeDetail | null>(null)
const detailError = ref<ApiError | null>(null)
const tab = ref("0")
const editing = ref(false)
const draft = ref<Record<string, string>>({})
const pick = ref("")
const pickTitle = ref("")
const picking = ref(false)
const packet = ref<PacketRow[]>([])
const places = ref<QuotePlaces>({ origin: "", destination: "" })
const newType = ref<DocumentType | null>(null)
const uploaded = ref<{ name: string; file_name: string } | null>(null)
const action = ref<Action | null>(null)
const dialog = ref(false)
const now = ref(new Date())
const clock = window.setInterval(() => (now.value = new Date()), 30_000)
onBeforeUnmount(() => window.clearInterval(clock))

const closed = computed(() => !!detail.value && isClosed(detail.value))
// After a write the item reads again; until it lands the actions wait, so nothing starts on the old version.
const settling = ref(false)
const canWork = computed(() => !!detail.value?.can_work && !closed.value && !settling.value)
const target = computed(() =>
	detail.value?.document_type ? MATCH_TARGET[detail.value.document_type] : undefined,
)
const rows = computed(() => (detail.value ? fieldRows(detail.value) : []))
const edits = computed(() => (detail.value ? changedFields(detail.value, draft.value) : []))
// A record picked but not matched yet: Confirm would file on the old one, so it waits for Match.
const pending = computed(() => !!pick.value && pick.value !== (detail.value?.match?.name ?? ""))
const blocker = computed(() => {
	if (!detail.value) return null
	if (pending.value && !closed.value) return __("Click Match to use the record you picked first.")
	return confirmBlocker(detail.value)
})
// The files first, then the email's own text when there is any.
const tabs = computed(() => {
	const d = detail.value
	if (!d) return []
	const files = d.files.map((f, i) => ({ label: f.file_name, value: String(i) }))
	return d.body?.trim() ? [...files, { label: __("Email Text"), value: "body" }] : files
})
const shownFile = computed(() =>
	tab.value === "body" ? null : (detail.value?.files[Number(tab.value)] ?? null),
)
const moreOptions = computed(() => {
	const d = detail.value
	if (!d) return []
	return [
		...(d.reading ? [{ label: __("Read Again"), onClick: () => run("read_again") }] : []),
		{ label: __("Not Needed"), onClick: () => run("dismiss") },
	]
})

// Only the latest list read lands: a slow earlier one (another view, a live refresh) can't replace it.
let ticket = 0
// An edit holds refreshes for as long as it's open: its draft compares against the version it started from.
const held = () =>
	holdRefresh({
		dialog: dialog.value,
		editing: editing.value,
		picked: pending.value,
	})
let pages = 1
async function load(more = false) {
	const mine = ++ticket
	const asked = view.value
	loading.value = true
	try {
		let got: IntakePage
		if (more && page.value?.next_cursor) {
			const next = await get<IntakePage>(
				"vecto.api.intake.search",
				searchArgs(asked, "", page.value.next_cursor),
			)
			got = { ...next, items: [...page.value.items, ...next.items] }
		} else {
			got = await get<IntakePage>("vecto.api.intake.search", searchArgs(asked, ""))
			for (let i = 1; i < pages && got.next_cursor; i++) {
				const next = await get<IntakePage>(
					"vecto.api.intake.search",
					searchArgs(asked, "", got.next_cursor),
				)
				got = { ...next, items: [...got.items, ...next.items] }
			}
		}
		if (mine !== ticket || asked !== view.value) return
		if (more) pages += 1
		page.value = got
		error.value = null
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

// The detail follows the selection: an answer for one picked before, or one that lands mid-edit, is dropped.
let detailTicket = 0
async function loadDetail(name: string, force = false) {
	if (!force && held()) return
	const mine = ++detailTicket
	try {
		const got = await get<IntakeDetail>("vecto.api.intake.get", { name })
		if (mine !== detailTicket || selected.value !== name || (!force && held())) return
		const same = detail.value?.name === name
		detail.value = got
		detailError.value = null
		if (!same || Number(tab.value) >= got.files.length) tab.value = got.files.length ? "0" : "body"
		editing.value = false
		draft.value = draftFrom(got)
		pick.value = got.match?.name ?? ""
		pickTitle.value = got.match?.title ?? ""
		if (!same) picking.value = false
		packet.value = packetRows(got, packet.value)
	} catch (e) {
		if (mine === detailTicket && selected.value === name && (force || !held()))
			detailError.value = e as ApiError
	} finally {
		if (mine === detailTicket) settling.value = false
	}
}

function select(name: string | null) {
	if (name === selected.value && detail.value?.name === name) return
	selected.value = name
	editing.value = false
	picking.value = false
	pick.value = ""
	pickTitle.value = ""
	detail.value = null
	detailError.value = null
	packet.value = []
	places.value = { origin: "", destination: "" }
	if (name) loadDetail(name)
}

function move(step: number) {
	const items = page.value?.items ?? []
	const i = items.findIndex((x) => x.name === selected.value)
	const next = items[Math.min(items.length - 1, Math.max(0, i + step))]
	if (next) {
		select(next.name)
		document.querySelector<HTMLElement>(`[data-intake="${next.name}"]`)?.focus()
	}
}

// An item to open once the list for a new view loads (an upload made from Done opens in All).
let opening: string | null = null
watch(view, () => {
	pages = 1
	page.value = null
	select(opening)
	opening = null
	load()
})

// Refresh, asked for: a record picked but not matched is put back, so the latest version shows (after "Someone
// changed this item"). An open edit stays; Cancel discards it.
function refreshNow() {
	picking.value = false
	pick.value = detail.value?.match?.name ?? ""
	pickTitle.value = detail.value?.match?.title ?? ""
	load()
}

function startEdit() {
	if (!detail.value) return
	draft.value = draftFrom(detail.value)
	editing.value = true
}
function stopEdit() {
	editing.value = false
	if (detail.value) draft.value = draftFrom(detail.value)
}
function changeType(t: DocumentType) {
	if (!detail.value || t === detail.value.document_type) return
	newType.value = t
	run("type")
}

const writeArgs = computed<Record<string, unknown>>(() => {
	const d = detail.value
	const a = action.value
	if (a === "upload") return { files: uploaded.value ? [uploaded.value.name] : [] }
	if (!d || !a) return {}
	const base = { name: d.name, modified: d.modified }
	if (a === "type") return { ...base, document_type: newType.value }
	if (a === "edit") return { ...base, fields: edits.value }
	if (a === "match") return { ...base, doctype: target.value, record: pick.value }
	if (a === "decline") return { ...base, doctype: d.match?.doctype ?? target.value, record: null }
	if (a === "confirm") return { ...base, values: confirmValues(d, packet.value, places.value) }
	return base
})

function run(a: Action) {
	action.value = a
	dialog.value = true
}

// An upload that finishes while another preview is open waits for it to close: one dialog, one write.
let uploadWaiting = false
function onUploaded(file: { name?: string; file_name?: string }) {
	if (!file.name) return
	uploaded.value = { name: file.name, file_name: file.file_name ?? file.name }
	if (dialog.value) uploadWaiting = true
	else run("upload")
}
watch(dialog, (open) => {
	if (open || !uploadWaiting) return
	uploadWaiting = false
	action.value = null
	window.setTimeout(() => uploaded.value && run("upload"))
})
function onUploadFailed(e: unknown) {
	const message = e instanceof Error ? e.message : typeof e === "string" ? e : ""
	toast.error(
		message ? __("The file wasn't uploaded: {0}", [message]) : __("The file wasn't uploaded. Try again."),
	)
}

const DONE: Record<Action, () => string> = {
	upload: () => __("Added to Intake"),
	type: () => __("Type saved"),
	edit: () => __("Corrections saved"),
	match: () => __("Matched"),
	decline: () => __("Match dropped"),
	read_again: () => __("Vecto AI is reading it again"),
	dismiss: () => __("Marked Not Needed"),
	confirm: () => __("Filed"),
}
function onDone(result: WriteResult) {
	const done = action.value
	dialog.value = false
	action.value = null
	editing.value = false
	picking.value = false
	if (done) toast.success(DONE[done]())
	const made = (result.item as { name?: string } | undefined)?.name
	if (done === "upload" && made) {
		uploaded.value = null
		if (view.value === "done") {
			opening = made // the new item is open, not done: show it in All
			view.value = "all"
			return
		}
		select(made) // a new item starts clean: no places, files or pick from the one before
	} else if (selected.value) {
		settling.value = true
		loadDetail(selected.value, true)
	}
	load()
}

onMounted(() => load())
useLive(
	() => load(),
	() => ({ doctypes: ["Intake Item"], busy: held }),
)
</script>
