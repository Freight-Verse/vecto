<template>
	<!-- An AI Audit Log entry (brief 0048 part 2, board 95): who called which tool from where and how it ended, What
	     Changed, the arguments and result as kept (secrets masked), the preview-then-confirm chain that shares its
	     idempotency key, and the record. Entries can't be edited or deleted, so the page has no actions. -->
	<div
		class="relative flex h-full min-h-0 flex-col bg-vecto-paper text-shell"
		data-part="vecto.audit.entry"
	>
		<Teleport defer to="#page-crumb-extra">
			<ToneBadge v-if="entry" :label="modeLabel(entry)" :tone="modeTone(entry)" />
		</Teleport>

		<div v-if="error && !entry" class="m-4 flex flex-col items-start gap-3">
			<ErrorState :error="error" class="w-full" />
			<Button :label="__('Retry')" data-part="vecto.audit.entry.retry" @click="load" />
		</div>
		<div v-else-if="!entry" class="flex min-h-0 flex-1 gap-3 p-4" aria-busy="true">
			<div class="flex flex-1 flex-col gap-3">
				<div class="h-20 animate-pulse rounded-4 bg-vecto-line" />
				<div class="h-56 animate-pulse rounded-4 bg-vecto-line" />
			</div>
			<div class="h-72 w-80 animate-pulse rounded-4 bg-vecto-line" />
		</div>
		<div v-else class="flex min-h-0 flex-1 gap-3 overflow-auto p-4 max-lg:flex-col">
			<div class="flex min-w-0 flex-1 flex-col gap-3">
				<!-- Tool, Who, Source, Outcome. -->
				<div class="grid grid-cols-4 gap-3 max-xl:grid-cols-2" data-part="vecto.audit.entry.summary">
					<div v-for="f in summary" :key="f.label" :class="[CARD, 'min-w-0 px-3.5 py-3']">
						<div class="text-label text-vecto-ink-muted">{{ f.label }}</div>
						<div class="truncate font-semibold" :class="f.mono ? 'font-mono text-meta' : ''">
							{{ f.value }}
						</div>
						<div class="truncate text-label text-vecto-ink-muted">{{ f.sub }}</div>
					</div>
				</div>

				<!-- What Changed: the preview's field changes, Before and After. -->
				<section :class="CARD" :aria-label="__('What Changed')" data-part="vecto.audit.entry.changes">
					<div class="flex items-center gap-2 px-3.5 py-3">
						<h2 class="flex-1 font-semibold">{{ __("What Changed") }}</h2>
						<span v-if="entry.changes.length" class="text-label text-vecto-ink-muted">
							{{ changesCaption(entry) }}
						</span>
					</div>
					<table v-if="entry.changes.length" class="w-full border-t border-vecto-line text-left">
						<thead class="text-label text-vecto-ink-muted">
							<tr class="border-b border-vecto-line">
								<th class="w-1/3 px-3.5 py-2 font-medium">{{ __("Field") }}</th>
								<th class="w-1/3 px-3.5 py-2 font-medium">{{ __("Before") }}</th>
								<th class="w-1/3 px-3.5 py-2 font-medium">{{ __("After") }}</th>
							</tr>
						</thead>
						<tbody>
							<tr
								v-for="(c, i) in entry.changes"
								:key="i"
								class="border-b border-vecto-line last:border-b-0"
							>
								<td class="px-3.5 py-2 align-top">
									{{ fieldLabel(c.field) }}
									<span
										v-if="otherRecord(c)"
										class="block text-label text-vecto-ink-muted"
										>{{ otherRecord(c) }}</span
									>
								</td>
								<td class="break-words px-3.5 py-2 align-top text-vecto-ink-muted">
									{{ changeValue(c.from) }}
								</td>
								<td class="break-words px-3.5 py-2 align-top font-medium">
									{{ changeValue(c.to) }}
								</td>
							</tr>
						</tbody>
					</table>
					<p v-else class="border-t border-vecto-line px-3.5 py-3 text-vecto-ink-muted">
						{{ noChanges }}
					</p>
					<p
						v-if="entry.changes_omitted"
						class="border-t border-vecto-line px-3.5 py-2 text-label text-vecto-ink-muted"
					>
						{{
							entry.changes_omitted === 1
								? __("1 more change wasn't kept: the audit keeps up to 10 KB of changes.")
								: __(
										"{0} more changes weren't kept: the audit keeps up to 10 KB of changes.",
										[entry.changes_omitted],
									)
						}}
					</p>
				</section>

				<!-- Arguments and Result, as kept: secrets masked, private fields withheld. -->
				<div class="grid grid-cols-2 gap-3 max-xl:grid-cols-1">
					<section
						v-for="block in jsonBlocks"
						:key="block.label"
						:class="[CARD, 'min-w-0 px-3.5 py-3']"
						:aria-label="block.label"
						:data-part="`vecto.audit.entry.${block.part}`"
					>
						<h2 class="pb-2 font-semibold">{{ block.label }}</h2>
						<pre
							v-if="block.text"
							class="max-h-96 overflow-auto rounded-3 border border-vecto-line bg-vecto-paper px-3 py-2.5 font-mono text-meta leading-5"
							>{{ block.text }}</pre>
						<p v-else class="text-vecto-ink-muted">{{ __("Not kept for this call.") }}</p>
					</section>
				</div>

				<!-- The chat message behind a chat call: a slot until Vecto AI chat exists. -->
				<section
					:class="[CARD, 'px-3.5 py-3']"
					:aria-label="__('Conversation Context')"
					data-part="vecto.audit.entry.context"
				>
					<h2 class="pb-1 font-semibold">{{ __("Conversation Context") }}</h2>
					<p class="text-vecto-ink-muted">
						{{
							__(
								"Vecto AI chat isn't set up yet. When it is, the message that led to a chat call shows here; full chats stay in the chat.",
							)
						}}
					</p>
				</section>
			</div>

			<aside class="flex w-80 shrink-0 flex-col gap-3 max-lg:w-full">
				<!-- Preview, Then Confirm: every call with the same user, tool and idempotency key, in time order. -->
				<section
					:class="[CARD, 'px-3.5 py-3']"
					:aria-label="__('Preview, Then Confirm')"
					data-part="vecto.audit.entry.chain"
				>
					<h2 class="font-semibold">{{ __("Preview, Then Confirm") }}</h2>
					<p class="pb-2 text-label text-vecto-ink-muted">
						{{
							entry.has_key
								? __("These calls share one idempotency key (ADR-0003).")
								: __("This call had no idempotency key, so it stands alone.")
						}}
					</p>
					<ol>
						<li
							v-for="step in entry.chain"
							:key="step.name"
							class="flex items-start gap-2.5 border-b border-vecto-line py-2 last:border-b-0"
						>
							<span
								class="mt-1.5 size-2 shrink-0 rounded-full"
								:class="step.name === entry.name ? 'bg-vecto-ink' : 'bg-vecto-line'"
								aria-hidden="true"
							/>
							<div class="min-w-0 flex-1">
								<RouterLink
									v-if="step.name !== entry.name"
									:to="{
										name: 'ai-audit-entry',
										params: { entryRef: step.audit_number || step.name },
									}"
									class="font-medium hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
									>{{ stepTitle(step) }}</RouterLink
								>
								<span v-else class="font-medium" aria-current="page">{{
									stepTitle(step)
								}}</span>
								<div class="text-label text-vecto-ink-muted">
									{{ step.audit_number }} · {{ stepText(step) }}
								</div>
							</div>
							<ToneBadge :label="modeLabel(step)" :tone="modeTone(step)" />
						</li>
					</ol>
					<p
						v-if="entry.chain_total > entry.chain.length"
						class="pt-2 text-label text-vecto-ink-muted"
					>
						{{
							__("Showing {0} of {1} calls with this key.", [
								entry.chain.length,
								entry.chain_total,
							])
						}}
					</p>
				</section>

				<section
					:class="[CARD, 'px-3.5 py-3']"
					:aria-label="__('Record')"
					data-part="vecto.audit.entry.record"
				>
					<h2 class="pb-2 font-semibold">{{ __("Record") }}</h2>
					<dl class="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5">
						<template v-for="f in recordFields" :key="f.label">
							<dt class="text-vecto-ink-muted">{{ f.label }}</dt>
							<dd class="min-w-0 truncate text-right font-mono text-meta">
								<RouterLink
									v-if="f.to"
									:to="f.to"
									class="hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-vecto-signal"
									>{{ f.value }}</RouterLink
								>
								<template v-else>{{ f.value }}</template>
							</dd>
						</template>
					</dl>
				</section>
				<p class="px-1 text-label text-vecto-ink-muted">
					{{
						__(
							"Audit entries can't be edited or deleted, including by admins. How long they are kept isn't decided yet.",
						)
					}}
				</p>
			</aside>
		</div>
	</div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue"
import { RouterLink, useRouter } from "vue-router"
import { Button } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import { ApiError, get } from "@/api"
import { formatStamp } from "@/list/format"
import {
	changeValue,
	changesCaption,
	durationText,
	fieldLabel,
	jsonText,
	kindText,
	modeLabel,
	modeTone,
	outcomeText,
	recordPath,
	recordText,
	sourceLabel,
	stepText,
	type AuditChange,
	type AuditEntry,
	type AuditRow,
} from "@/modules/aiAudit"
import { useRecordTitle } from "@/recordTitle"
import { __ } from "@/translate"

const props = defineProps<{ entryRef: string }>()
const router = useRouter()
const CARD = "rounded-4 border border-vecto-line bg-vecto-raised"

const entry = ref<AuditEntry | null>(null)
const error = ref<ApiError | null>(null)
useRecordTitle(
	computed(() => entry.value?.audit_number ?? undefined),
	() => router.currentRoute.value.path,
)

// Only the latest read lands: one for an entry opened before can't replace it.
let reads = 0
async function load() {
	const mine = ++reads
	const ref_ = props.entryRef
	try {
		const got = await get<AuditEntry>("vecto.api.tool_audit.get", { ref: ref_ })
		if (mine !== reads || ref_ !== props.entryRef) return
		entry.value = got
		error.value = null
	} catch (e) {
		if (mine !== reads) return
		error.value = e instanceof ApiError ? e : new ApiError([{ code: "LOAD_FAILED", message: String(e) }])
	}
}
onMounted(load)
watch(
	() => props.entryRef,
	() => {
		entry.value = null
		error.value = null
		load()
	},
)

const summary = computed(() => {
	const e = entry.value
	if (!e) return []
	return [
		{ label: __("Tool"), value: e.tool, sub: kindText(e), mono: true },
		{ label: __("Who"), value: e.user_name || e.user || "—", sub: e.user_name ? e.user : "" },
		{
			label: __("Source"),
			value: sourceLabel(e.source),
			sub: e.key_kind === "Personal" ? __("Answered with their own key") : (e.method ?? ""),
		},
		{ label: __("Outcome"), value: outcomeText(e), sub: durationText(e.duration_ms) },
	]
})

const noChanges = computed(() => {
	const e = entry.value
	if (!e) return ""
	if (e.mode === "Read") return __("Nothing changed: this call only read data.")
	if (e.mode === "Denied" || e.mode === "Error") return __("Nothing changed: the call was refused.")
	return __("No changes were kept for this call.")
})

/** A change about another record than the entry's (a tender's load) names it under the field. */
function otherRecord(c: AuditChange): string {
	const e = entry.value
	if (!c.doctype || !e?.record) return ""
	return c.doctype === e.record.doctype && (!c.name || c.name === e.record.name || c.name === "new")
		? ""
		: __(c.doctype)
}

const jsonBlocks = computed(() => {
	const e = entry.value
	if (!e) return []
	return [
		{ label: __("Arguments"), part: "args", text: jsonText(e.args) },
		{ label: __("Result"), part: "result", text: jsonText(e.result) },
	]
})

// The badge beside it names the mode; the title is the time.
function stepTitle(step: AuditRow): string {
	return formatStamp(step.time)
}

const recordFields = computed(() => {
	const e = entry.value
	if (!e) return []
	const path = recordPath(e.record)
	return [
		{ label: __("Audit ID"), value: e.audit_number ?? "—", to: null },
		{
			label: e.record?.doctype ? __(e.record.doctype) : __("Record"),
			value: recordText(e),
			to: path,
		},
		{ label: __("Time"), value: formatStamp(e.time), to: null },
		{ label: __("Idempotency Key"), value: e.has_key ? __("Kept") : __("None"), to: null },
	]
})
</script>
