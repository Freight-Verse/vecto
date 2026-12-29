<template>
	<!-- A claim (brief 0044 part 2, boards 84 and 85): the four amounts, What Happened, Photos and Documents, the
	     Amounts table, and the rail with Who Pays, Progress and Deadlines. Before filing it's edited in place and saved
	     with a preview; File, Record Payment, Settle, Deny and Reopen each preview first. Sections have stable IDs. -->
	<div class="relative flex h-full min-h-0 flex-col bg-vecto-paper text-shell">
		<Teleport defer to="#page-crumb-extra">
			<ToneBadge v-if="claim" :label="claim.status" :tone="claimTone(claim)" />
			<span v-if="dirty" class="ml-1 flex items-center gap-1.25 text-label text-vecto-ink-muted">
				<span class="size-1.5 rounded-full bg-vecto-warning" aria-hidden="true" />
				{{ __("Unsaved changes") }}
			</span>
		</Teleport>
		<Teleport defer to="#page-actions">
			<template v-if="claim">
				<Dropdown :options="moreActions" placement="right">
					<Button
						variant="ghost"
						icon="lucide-more-horizontal"
						:aria-label="__('More Actions')"
						:tooltip="__('More Actions')"
					/>
				</Dropdown>
				<Button
					v-if="editable.size"
					variant="solid"
					:label="__('Save')"
					:tooltip="__('Save (⌘S)')"
					:disabled="!dirty"
					:loading="save.state.busy && save.state.step === 'idle'"
					@click="startSave"
				/>
			</template>
		</Teleport>

		<ErrorState v-if="error && !claim" :error="error" class="m-4" @retry="fetchClaim" />
		<div v-else-if="!claim" class="flex min-h-0 flex-1" aria-busy="true">
			<div class="flex flex-1 flex-col gap-3 p-4">
				<div class="h-20 animate-pulse rounded-4 bg-vecto-line" />
				<div class="h-28 animate-pulse rounded-4 bg-vecto-line" />
				<div class="h-40 animate-pulse rounded-4 bg-vecto-line" />
			</div>
			<div class="w-[20rem] border-l border-vecto-line p-3.5">
				<div class="h-80 animate-pulse rounded-4 bg-vecto-line" />
			</div>
		</div>
		<div v-else class="flex min-h-0 flex-1 overflow-auto">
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
										[claim.claim_number],
									)
								: __(
										"{0} was changed by someone else. Your unsaved edits are kept until you load the latest.",
										[claim.claim_number],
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
				<div
					v-if="claim.over_insurance"
					role="status"
					class="rounded-4 bg-vecto-warning-tint px-3 py-2.5 text-vecto-warning-ink"
					data-part="vecto.claims.claim.over_insurance"
				>
					{{ __("The net claim is above the carrier's cargo insurance limit.") }}
				</div>

				<!-- Board 84's tiles, from the saved claim. -->
				<div class="grid grid-cols-4 gap-3" data-part="vecto.claims.claim.amounts.tiles">
					<div
						v-for="t in tiles(claim)"
						:key="t.key"
						class="rounded-4 border border-vecto-line bg-vecto-raised px-3 py-2.5"
					>
						<div class="text-meta text-vecto-ink-muted">{{ t.label }}</div>
						<div class="text-[17px] font-semibold tabular-nums">{{ t.value }}</div>
						<div class="text-label text-vecto-ink-muted">{{ t.note }}</div>
					</div>
				</div>

				<RecordFieldsSection
					id="vecto.claims.claim.what_happened"
					v-model:draft="detailDraft"
					:title="__('What Happened')"
					grid="grid-cols-2"
					:fields="whatFields"
					:record="record"
					:editable="editable.has('what_happened')"
					:field-errors="fieldErrors"
				/>

				<section
					class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
					data-part="vecto.claims.claim.files"
					aria-labelledby="vecto.claims.claim.files.title"
				>
					<div class="mb-2.5 flex items-center gap-2">
						<h2 id="vecto.claims.claim.files.title" class="flex-1 font-semibold">
							{{ __("Photos and Documents · {0}", [claim.attachments.length]) }}
						</h2>
						<FileUploader
							v-if="canUpload"
							doctype="Claim"
							:docname="claim.name"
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
					<div v-if="claim.attachments.length" class="grid grid-cols-6 gap-2">
						<a
							v-for="f in claim.attachments"
							:key="f.name"
							:href="f.file_url"
							target="_blank"
							rel="noopener"
							class="group relative flex aspect-[4/3] items-end overflow-hidden rounded-4 border border-vecto-line bg-vecto-surface focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
							:aria-label="__('Open {0}', [f.file_name])"
						>
							<img
								v-if="f.is_image"
								:src="f.file_url"
								alt=""
								class="absolute inset-0 size-full object-cover"
								loading="lazy"
							/>
							<span
								v-else
								class="lucide-file-text absolute left-1/2 top-[38%] size-6 -translate-x-1/2 -translate-y-1/2 text-vecto-ink-muted"
								aria-hidden="true"
							/>
							<span
								class="relative m-1.5 max-w-[calc(100%-12px)] truncate rounded-3 bg-vecto-raised px-1.5 py-0.5 text-label"
							>
								{{ f.file_name }}
							</span>
						</a>
					</div>
					<div v-else class="text-meta text-vecto-ink-muted">
						{{
							__("No photos or documents yet. Upload the POD, photos, the BOL and the invoice.")
						}}
					</div>
				</section>

				<!-- Amounts: the lines, editable before filing; the totals under them are the server's. -->
				<EditableRows
					v-if="editable.has('lines')"
					part="vecto.claims.claim.lines"
					:title="__('Amounts')"
					:add-label="__('Add Line')"
					:empty="__('No lines yet. Add the product lost or damaged, salvage and freight.')"
					:columns="LINE_COLUMNS"
					:rows="draft?.tables.lines ?? null"
					:saved="[]"
					:row-errors="{}"
					:error="fieldErrors.lines"
					@add="draft?.tables.lines.push(newLine())"
					@check="
						(i: number, key: string, on: boolean) =>
							draft && (draft.tables.lines[i][key] = on ? 1 : 0)
					"
					@remove="(i) => draft?.tables.lines.splice(i, 1)"
				/>
				<section
					class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
					data-part="vecto.claims.claim.amounts"
					aria-labelledby="vecto.claims.claim.amounts.title"
				>
					<h2 id="vecto.claims.claim.amounts.title" class="px-3.5 py-3 font-semibold">
						{{ editable.has("lines") ? __("Amounts as Saved") : __("Amounts") }}
					</h2>
					<table class="w-full table-fixed border-collapse tabular-nums">
						<thead>
							<tr>
								<th scope="col" :class="[TH, 'w-[55%]']">{{ __("Line") }}</th>
								<th scope="col" :class="[TH, 'w-[20%] text-right']">{{ __("Amount") }}</th>
								<th scope="col" :class="TH">{{ __("Source") }}</th>
							</tr>
						</thead>
						<tbody>
							<tr v-for="l in claim.lines" :key="l.name" class="h-9">
								<td :class="TD">{{ l.description }}</td>
								<td :class="TD" class="text-right">{{ lineAmount(l, claim.currency) }}</td>
								<td :class="TD" class="text-meta text-vecto-ink-muted">
									{{ lineSource(l) }}
								</td>
							</tr>
							<tr class="h-9">
								<th scope="row" :class="TD" class="text-left font-semibold">
									{{ __("Proposed Net Claim") }}
								</th>
								<td :class="TD" class="text-right font-semibold">
									{{ formatAmount(claim.net_claim, claim.currency) }}
								</td>
								<td :class="TD" />
							</tr>
							<tr v-if="claim.insurance_limit !== null" class="h-9">
								<td :class="TD">{{ __("Carrier Cargo Insurance Limit") }}</td>
								<td :class="TD" class="text-right">
									{{ formatAmount(claim.insurance_limit, claim.insurance_currency) }}
								</td>
								<td :class="TD" class="text-meta text-vecto-ink-muted">
									{{ __("From the carrier's record") }}
								</td>
							</tr>
						</tbody>
					</table>
				</section>

				<section
					v-if="claim.payments.length"
					class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
					data-part="vecto.claims.claim.payments"
					aria-labelledby="vecto.claims.claim.payments.title"
				>
					<h2 id="vecto.claims.claim.payments.title" class="px-3.5 py-3 font-semibold">
						{{ __("Payments") }}
					</h2>
					<table class="w-full table-fixed border-collapse tabular-nums">
						<thead>
							<tr>
								<th scope="col" :class="TH">{{ __("Paid On") }}</th>
								<th scope="col" :class="TH">{{ __("Paid By") }}</th>
								<th scope="col" :class="TH">{{ __("Reference") }}</th>
								<th scope="col" :class="[TH, 'text-right']">{{ __("Amount") }}</th>
							</tr>
						</thead>
						<tbody>
							<tr v-for="p in claim.payments" :key="p.name" class="h-9">
								<td :class="TD">{{ formatDate(p.paid_on) }}</td>
								<td :class="TD">{{ __(p.payer) }}</td>
								<td :class="TD">{{ p.reference || "—" }}</td>
								<td :class="TD" class="text-right">
									{{ formatAmount(p.amount, claim.currency) }}
								</td>
							</tr>
						</tbody>
					</table>
				</section>

				<RecordFieldsSection
					v-if="showAnswers"
					id="vecto.claims.claim.carrier_answers"
					v-model:draft="detailDraft"
					:title="__('Carrier Answers')"
					grid="grid-cols-2"
					:fields="answerFields"
					:record="record"
					:editable="editable.has('acknowledged_on')"
					:field-errors="fieldErrors"
				/>
			</div>

			<aside
				class="flex w-[21rem] shrink-0 flex-col gap-3 border-l border-vecto-line px-3.5 py-3.5"
				:aria-label="__('Who Pays, Progress and Deadlines')"
			>
				<RecordFieldsSection
					id="vecto.claims.claim.who_pays"
					v-model:draft="detailDraft"
					:title="__('Who Pays')"
					grid="grid-cols-1"
					:fields="whoFields"
					:record="record"
					:editable="editable.has('responsible_party')"
					:field-errors="fieldErrors"
				/>
				<div v-if="buttons.length" class="flex flex-col gap-2" data-part="vecto.claims.claim.actions">
					<Button
						v-for="a in buttons"
						:key="a"
						:variant="a === buttons[buttons.length - 1] ? 'solid' : 'subtle'"
						:label="ACTION_LABELS[a]"
						:disabled="dirty"
						:tooltip="dirty ? __('Save or discard your changes first') : undefined"
						@click="openAction(a)"
					/>
				</div>

				<section
					class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
					data-part="vecto.claims.claim.progress"
					aria-labelledby="vecto.claims.claim.progress.title"
				>
					<h2 id="vecto.claims.claim.progress.title" class="mb-2.5 font-semibold">
						{{ __("Progress") }}
					</h2>
					<ol class="flex flex-col gap-2.5">
						<li v-for="s in claim.progress" :key="s.step" class="flex gap-2.5">
							<span
								class="mt-1 size-2.5 shrink-0 rounded-full"
								:class="s.done ? 'bg-vecto-success' : 'border border-vecto-line-strong'"
								aria-hidden="true"
							/>
							<div>
								<div :class="s.done ? 'font-medium' : ''">
									{{ s.label }}
									<span class="sr-only">{{ s.done ? __("done") : __("not yet") }}</span>
								</div>
								<div class="text-label text-vecto-ink-muted">{{ stepNote(s) }}</div>
							</div>
						</li>
					</ol>
					<div v-if="claim.denied_reason" class="mt-2.5 text-meta text-vecto-danger-ink">
						{{ __("Denied: {0}", [claim.denied_reason]) }}
					</div>
				</section>

				<section
					class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
					data-part="vecto.claims.claim.deadlines"
					aria-labelledby="vecto.claims.claim.deadlines.title"
				>
					<h2 id="vecto.claims.claim.deadlines.title" class="mb-2.5 font-semibold">
						{{ __("Deadlines") }}
					</h2>
					<dl class="flex flex-col gap-1.5">
						<div v-for="d in deadlineRows(claim)" :key="d.key" class="flex gap-3">
							<dt class="flex-1 text-vecto-ink-secondary">{{ d.label }}</dt>
							<dd :class="d.done ? 'text-vecto-ink-muted line-through' : 'font-medium'">
								{{ d.value }}
							</dd>
						</div>
					</dl>
					<p class="mt-2.5 text-label text-vecto-ink-muted">
						{{
							__(
								"From Settings → Vecto Settings → Claims. The defaults follow the US carrier claim rules; check with your counsel for your contracts.",
							)
						}}
					</p>
				</section>
			</aside>
		</div>

		<ClaimActionDialog
			v-if="actionClaim && action"
			v-model:open="actionOpen"
			:action="action"
			:claim="actionClaim"
			@done="onActionDone"
		/>
		<SavePreviewDialog
			:open="save.state.step === 'preview'"
			:title="__('Save {0}', [claim?.claim_number || ''])"
			:rows="diffRows"
			:warnings="previewWarnings"
			:busy="save.state.busy"
			@back="save.reset()"
			@confirm="confirmSave"
		/>
	</div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRouter, type RouteLocationNormalized } from "vue-router"
import { Button, dialog, Dropdown, FileUploader, toast } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import ClaimActionDialog from "@/components/claims/ClaimActionDialog.vue"
import EditableRows, { type RowColumn } from "@/components/form/EditableRows.vue"
import RecordFieldsSection, { type RecordField } from "@/components/form/RecordFieldsSection.vue"
import SavePreviewDialog, { type DiffRow } from "@/components/form/SavePreviewDialog.vue"
import { ApiError, get } from "@/api"
import { claimChanges, claimDraft, createClaimSave, newLine } from "@/claimEdit"
import { TABLE_TD as TD, TABLE_TH as TH } from "@/list/columns"
import { formatAmount, formatDate, formatDay } from "@/list/format"
import { errorsByField, type PreviewChange } from "@/loadEdit"
import {
	ACTION_LABELS,
	actionButtons,
	CLAIM_TYPES,
	claimTone,
	deadlineRows,
	editableFields,
	LINE_KINDS,
	OPEN_CATEGORIES,
	lineAmount,
	lineSource,
	lineText,
	PARTIES,
	stepNote,
	tiles,
	type ClaimAction,
	type ClaimDetail,
} from "@/modules/claims"
import { useLive } from "@/realtime"
import type { RecordDraft } from "@/recordDraft"
import { useRecordTitle } from "@/recordTitle"
import type { WriteResult } from "@/writeFlow"
import { __ } from "@/translate"

const props = defineProps<{ claimRef: string }>()
const router = useRouter()

const claim = ref<ClaimDetail | null>(null)
const error = ref<ApiError | null>(null)
useRecordTitle(
	computed(() => claim.value?.claim_number),
	() => router.currentRoute.value.path,
)

// --- fields -------------------------------------------------------------------------------------------------------
// The statuses a save may pick before filing (Collecting Evidence, Under Review), as named in Settings.
const openStatuses = ref<string[]>([])
async function loadStatuses() {
	try {
		const got = await get<{ statuses: { name: string; category: string; is_active: 0 | 1 }[] }>(
			"vecto.api.claim_status.search",
		)
		openStatuses.value = got.statuses
			.filter((s) => s.is_active && (OPEN_CATEGORIES as string[]).includes(s.category))
			.map((s) => s.name)
	} catch {
		openStatuses.value = [] // the status stays as it is; the rest of the claim still edits
	}
}
const whatFields = computed<RecordField[]>(() => [
	...(openStatuses.value.length
		? [
				{
					key: "status",
					label: __("Status"),
					kind: "select",
					options: [...new Set([...openStatuses.value, String(claim.value?.status ?? "")])].filter(
						Boolean,
					),
				} as RecordField,
			]
		: []),
	{ key: "claim_type", label: __("Claim Type"), kind: "select", options: [...CLAIM_TYPES], required: true },
	{ key: "reported_by", label: __("Reported By") },
	{ key: "what_happened", label: __("What Happened"), kind: "textarea", wide: true },
])
const whoFields = computed<RecordField[]>(() => {
	const party = (draft.value?.fields.responsible_party ?? claim.value?.responsible_party) as string | null
	return [
		{ key: "responsible_party", label: __("Responsible"), kind: "select", options: [...PARTIES] },
		...(party === "Carrier"
			? [
					{
						key: "responsible_carrier",
						label: __("Carrier"),
						kind: "link",
						link: { doctype: "Carrier", titleField: "carrier_name" },
					} as RecordField,
				]
			: []),
		{
			key: "why",
			label: __("Why"),
			kind: "textarea",
			help: __("What the BOL, POD and photos show. Needed when the load's carrier isn't responsible."),
		},
		{ key: "insurer", label: __("Insurer") },
		{ key: "policy_number", label: __("Policy Number") },
		{
			key: "customer_remedy",
			label: __("Customer"),
			help: __("For example: credit memo after recovery"),
		},
		{
			key: "file_to",
			label: __("File To"),
			kind: "email",
			help: __("The carrier's claims email. One address."),
		},
		// Once filed, Notes moves to Carrier Answers, so it shows (and edits) in one place.
		...(showAnswers.value ? [] : [{ key: "notes", label: __("Notes"), kind: "textarea" } as RecordField]),
	]
})
const showAnswers = computed(
	() => !!(claim.value?.filed_on || claim.value?.acknowledged_on || claim.value?.decided_on),
)
const answerFields: RecordField[] = [
	{ key: "acknowledged_on", label: __("Carrier Acknowledged On"), kind: "date" },
	{ key: "decided_on", label: __("Carrier Decided On"), kind: "date" },
	{ key: "notes", label: __("Notes"), kind: "textarea", wide: true },
]
const record = computed<Record<string, unknown>>(() => (claim.value ? { ...claim.value } : {}))

const LINE_COLUMNS: RowColumn[] = [
	{ key: "kind", label: __("Kind"), width: "14%", kind: "select", options: LINE_KINDS, required: true },
	{ key: "description", label: __("Line"), width: "38%", required: true, strong: true },
	{ key: "amount", label: __("Amount"), width: "14%", kind: "number" },
	{ key: "source", label: __("Source"), width: "20%" },
	{ key: "claimed", label: __("Claimed"), width: "10%", kind: "check" },
]

// --- reading the claim, and keeping it current ---------------------------------------------------------------------
let reads = 0
async function fetchClaim() {
	const mine = ++reads
	const ref_ = props.claimRef
	try {
		const fresh = await get<ClaimDetail>("vecto.api.claim.get", { name: ref_ })
		if (mine !== reads || ref_ !== props.claimRef) return // another claim, or a newer read
		error.value = null
		apply(fresh)
	} catch (e) {
		if (mine === reads && ref_ === props.claimRef)
			error.value =
				e instanceof ApiError ? e : new ApiError([{ code: "LOAD_FAILED", message: String(e) }])
	}
}
// A live read while you edit, or while the save preview is open, waits: your draft, its baseline and the `modified`
// it saves against stay as you opened them until you load the latest.
const pending = ref<ClaimDetail | null>(null)
let liveReads = 0
async function onLive() {
	const mine = ++liveReads
	const ref_ = props.claimRef
	try {
		const fresh = await get<ClaimDetail>("vecto.api.claim.get", { name: ref_ })
		if (mine !== liveReads || ref_ !== props.claimRef || !claim.value) return
		// What you may do can change without the claim changing (a role, a share): handled like a new version, so
		// unsaved edits wait for Load Latest rather than being dropped or kept where they no longer save.
		const sameRights =
			fresh.can_edit === claim.value.can_edit &&
			JSON.stringify(fresh.actions) === JSON.stringify(claim.value.actions)
		if (fresh.modified === claim.value.modified && sameRights) {
			// The same version, but a new photo or a settings change shows at once.
			claim.value.attachments = fresh.attachments
			claim.value.progress = fresh.progress
			claim.value.deadlines = fresh.deadlines
			claim.value.rules = fresh.rules
			// A status renamed or recoloured in Settings changes no claim.
			// A rename keeps the picker in step: the baseline, and the draft unless you picked another status.
			const renamed = fresh.status !== claim.value.status
			if (renamed && original.value && draft.value) {
				if (draft.value.fields.status === original.value.fields.status)
					draft.value.fields.status = fresh.status
				original.value.fields.status = fresh.status
			}
			claim.value.status = fresh.status
			claim.value.status_color = fresh.status_color
			// Worked out from the carrier: its insurance can change without the claim changing.
			claim.value.insurance_limit = fresh.insurance_limit
			claim.value.insurance_currency = fresh.insurance_currency
			claim.value.over_insurance = fresh.over_insurance
			return
		}
		if (dirty.value || save.value.state.step !== "idle") pending.value = fresh
		else apply(fresh)
	} catch {
		// A failed background read changes nothing on screen; the next event or poll tries again.
	}
}
useLive(onLive, () => (claim.value ? { doc: { doctype: "Claim", name: claim.value.name } } : null))
// Statuses added, turned off or renamed in Settings: the picker follows, whichever claim they belong to.
useLive(loadStatuses, () => ({ doctypes: ["Claim Status"] }))

/** Show `fresh`. With `keepEdits`, your unsaved changes go on top of it (Load Latest), where the latest still has the
 * value you started from; a field someone else changed too keeps theirs. */
function apply(fresh: ClaimDetail, keepEdits = false) {
	++liveReads
	const before = original.value
	const mine = draft.value
	pending.value = null
	claim.value = fresh
	const editableNow = editableFields(fresh).size > 0
	original.value = editableNow ? claimDraft(fresh) : null
	draft.value = editableNow ? claimDraft(fresh) : null
	if (keepEdits && before && mine && draft.value) {
		const edits = claimChanges(before, mine, fresh)
		const theirs = claimChanges(before, draft.value, fresh)
		const dropped: string[] = []
		for (const field of Object.keys(edits)) {
			if (field in theirs) dropped.push(field)
			else if (field in mine.tables)
				draft.value.tables[field] = JSON.parse(JSON.stringify(mine.tables[field]))
			else draft.value.fields[field] = mine.fields[field]
		}
		if (dropped.length)
			toast.warning(
				__("Someone else changed {0} too: their version is kept, your edit there was dropped.", [
					dropped.map((f) => LABELS[f] ?? f).join(", "),
				]),
			)
	}
}

function confirmDrop(fresh: ClaimDetail) {
	dialog.danger({
		title: __("This claim can no longer be edited this way"),
		message: __("{0} is now {1}. Your unsaved changes can't be kept on it.", [
			fresh.claim_number,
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
	if (save.value.state.busy) return
	const ref_ = props.claimRef
	let fresh = pending.value
	if (!fresh) {
		try {
			fresh = await get<ClaimDetail>("vecto.api.claim.get", { name: ref_ })
		} catch {
			if (ref_ === props.claimRef) toast.error(__("Couldn't load the latest version. Try again."))
			return
		}
		if (ref_ !== props.claimRef) return
	}
	// Edits a save could make now, but not on the latest stage (it was filed meanwhile): they can't be kept.
	const stillEditable = Object.keys(changes.value).every((f) => editableFields(fresh!).has(f))
	if (dirty.value && !stillEditable) return confirmDrop(fresh)
	save.value.reset()
	apply(fresh, true)
}

const moreActions = computed(() => [
	{
		label: __("Open Load"),
		icon: "lucide-truck",
		onClick: () =>
			claim.value?.load_number &&
			router.push({ name: "load", params: { loadRef: claim.value.load_number } }),
	},
	{
		label: __("Open in Desk"),
		icon: "lucide-external-link",
		onClick: () => claim.value && (window.location.href = `/app/claim/${claim.value.name}`),
	},
])

// --- editing ------------------------------------------------------------------------------------------------------
const original = ref<RecordDraft | null>(null)
const draft = ref<RecordDraft | null>(null)
// The field sections bind to the draft only for the fields this stage allows; otherwise they show the saved claim.
const detailDraft = computed({
	get: () => draft.value,
	set: (v) => (draft.value = v),
})
const editable = computed(() => (claim.value ? editableFields(claim.value) : new Set<string>()))
const canUpload = computed(() => !!claim.value && editable.value.has("lines"))
const save = ref(createClaimSave(props.claimRef))
const changes = computed(() =>
	original.value && draft.value && claim.value
		? claimChanges(original.value, draft.value, claim.value)
		: {},
)
const dirty = computed(() => Object.keys(changes.value).length > 0)
const fieldErrors = computed(() => errorsByField(save.value.state.errors))
const errorList = computed(() => save.value.state.errors.map((e) => e.message))

// A photo or document went up: show it (progress moves to Evidence Collected) without touching your edits.
function onUploadFailed(e: unknown) {
	const message = e instanceof Error ? e.message : typeof e === "string" ? e : ""
	toast.error(
		message ? __("The file wasn't uploaded: {0}", [message]) : __("The file wasn't uploaded. Try again."),
	)
}
async function onUploaded() {
	toast.success(__("Uploaded"))
	await onLive()
}

// --- actions (File, Record Payment, Settle, Deny, Reopen) -----------------------------------------------------------
const buttons = computed(() => actionButtons(claim.value?.actions))
const action = ref<ClaimAction | null>(null)
const actionOpen = ref(false)
// The claim as it was when the action opened: a live update meanwhile doesn't move its `modified`, so the server
// still refuses the action if someone changed the claim since (RECORD_CHANGED).
const actionClaim = ref<ClaimDetail | null>(null)
function openAction(a: ClaimAction) {
	if (!claim.value) return
	action.value = a
	actionClaim.value = JSON.parse(JSON.stringify(claim.value))
	actionOpen.value = true
}
function onActionDone(result: WriteResult) {
	const done = action.value
	if (actionClaim.value?.name !== claim.value?.name) return // finished after you moved to another claim
	const after = result.claim as ClaimDetail | undefined
	if (after && after.name === claim.value?.name) {
		if (dirty.value || save.value.state.step !== "idle") pending.value = after
		else apply(after)
	} else void fetchClaim()
	if (done === "file") toast.success(__("Filed: the email to the carrier is queued to go out"))
	else if (done) toast.success(__("{0}: done", [ACTION_LABELS[done]]))
}

// --- saving -------------------------------------------------------------------------------------------------------
async function startSave() {
	if (!claim.value || !dirty.value || save.value.state.step !== "idle") return
	const sent = JSON.stringify(changes.value)
	await save.value.runPreview(changes.value, claim.value.modified)
	if ((save.value.state.step as string) === "preview" && JSON.stringify(changes.value) !== sent) {
		save.value.reset()
		toast.warning(__("You changed the claim while the preview loaded. Save again to see it."))
	}
}
async function confirmSave() {
	if (!claim.value) return
	await save.value.confirm(claim.value.modified)
	if (save.value.state.step === "done") {
		const number = claim.value.claim_number
		const saved = (save.value.state.result as { claim?: ClaimDetail } | null)?.claim
		save.value.reset()
		if (saved?.name === claim.value.name) apply(saved)
		else await fetchClaim()
		toast.success(__("Saved {0}", [number]))
	}
}

const LABELS: Record<string, string> = {
	status: __("Status"),
	claim_type: __("Claim Type"),
	what_happened: __("What Happened"),
	reported_by: __("Reported By"),
	responsible_party: __("Responsible"),
	responsible_carrier: __("Responsible Carrier"),
	why: __("Why"),
	insurer: __("Insurer"),
	policy_number: __("Policy Number"),
	customer_remedy: __("Customer"),
	file_to: __("File To"),
	notes: __("Notes"),
	acknowledged_on: __("Carrier Acknowledged On"),
	decided_on: __("Carrier Decided On"),
	lines: __("Lines"),
	claimed_amount: __("Claimed"),
	salvage_amount: __("Salvage"),
	freight_amount: __("Freight"),
	net_claim: __("Proposed Net Claim"),
	next_deadline: __("Next Deadline"),
}
const MONEY = new Set(["claimed_amount", "salvage_amount", "freight_amount", "net_claim"])
const DATES = new Set(["acknowledged_on", "decided_on", "next_deadline"])
function showValue(field: string, value: unknown, side: "from" | "to"): string {
	if (field === "lines") {
		const preview = save.value.state.preview as { claim?: ClaimDetail } | null
		const rows = (side === "from" ? claim.value : preview?.claim)?.lines ?? []
		const cur = claim.value?.currency ?? null
		return rows.length ? rows.map((l) => lineText(l, cur)).join("; ") : __("None")
	}
	if (value === null || value === undefined || value === "") return "—"
	if (MONEY.has(field)) return formatAmount(Number(value), claim.value?.currency ?? null)
	if (DATES.has(field)) return formatDay(String(value).slice(0, 10))
	if (field === "responsible_carrier") {
		const preview = save.value.state.preview as { claim?: ClaimDetail } | null
		const source = side === "from" ? claim.value : preview?.claim
		if (source?.responsible_carrier === value && source.responsible_carrier_title)
			return source.responsible_carrier_title
	}
	return String(value)
}
// The dry run's warnings (above the carrier's insurance) show before Confirm, not after.
const previewWarnings = computed(
	() => ((save.value.state.preview as { warnings?: string[] } | null)?.warnings ?? []) as string[],
)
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
		message: __("Your changes to this claim haven’t been saved. If you leave now they are lost."),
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
onBeforeRouteUpdate((to, from) => (to.params.claimRef === from.params.claimRef ? true : guard(to)))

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
})

watch(
	() => props.claimRef,
	(ref_) => {
		save.value = createClaimSave(ref_)
		claim.value = pending.value = null
		original.value = draft.value = null
		error.value = null
		actionOpen.value = false
		action.value = actionClaim.value = null
		fetchClaim()
		loadStatuses()
	},
	{ immediate: true },
)
</script>
