<template>
	<!-- A short "new record" dialog (New Customer, New Carrier; briefs 0021, 0022): a few fields, the rest on the full
	     form. Create checks with a dry run, then creates once with one idempotency key, as New Load does. -->
	<Dialog v-model:open="open" size="xl" bare>
		<div class="flex max-h-[calc(100vh-48px)] flex-col text-shell">
			<div class="flex items-start gap-2.5 border-b border-vecto-line px-4 pb-3 pt-3.5">
				<div class="min-w-0 flex-1">
					<Dialog.Title class="text-[15px] font-semibold tracking-[-0.01em]">
						{{ title }}
					</Dialog.Title>
					<div class="mt-0.5 text-meta text-vecto-ink-muted">
						{{ subtitle }}
					</div>
				</div>
				<Button
					variant="ghost"
					icon="lucide-x"
					:aria-label="__('Close')"
					:tooltip="__('Close (Esc)')"
					@click="open = false"
				/>
			</div>

			<div class="flex min-h-0 flex-1 flex-col gap-3 overflow-auto px-4 py-3.5">
				<div
					v-if="errors.length"
					role="alert"
					class="rounded-3 bg-vecto-danger-tint px-2.5 py-2 text-vecto-danger-ink"
				>
					{{ __("Check the fields below, then try again.") }}
					<div v-for="(m, i) in otherErrors" :key="i">{{ m }}</div>
				</div>
				<!-- Above the fields, e.g. New Carrier's Look Up: `fill` sets fields for the user to review. -->
				<slot name="top" :fill="fill" />
				<div class="grid grid-cols-2 gap-x-3.5 gap-y-3">
					<label
						v-for="f in fields"
						:key="f.key"
						class="flex min-w-0 flex-col gap-0.75"
						:class="f.wide ? 'col-span-2' : ''"
					>
						<span class="text-meta text-vecto-ink-muted">
							{{ f.label }}<span v-if="f.required" class="text-vecto-danger-ink"> *</span>
						</span>
						<LinkValue
							v-if="f.link"
							:label="f.label"
							:doctype="f.link.doctype"
							:title-field="f.link.titleField"
							:model-value="values[f.key] ?? ''"
							:class="invalid(f.key)"
							@update:model-value="(v) => (values[f.key] = v || null)"
						/>
						<Select
							v-else-if="f.options"
							:model-value="values[f.key] ?? ''"
							:options="f.options.map((o) => ({ label: __(o), value: o }))"
							:aria-label="f.label"
							:class="invalid(f.key)"
							@update:model-value="(v) => (values[f.key] = v ? String(v) : null)"
						/>
						<TextInput
							v-else
							:model-value="values[f.key] ?? ''"
							:type="f.type ?? 'text'"
							:placeholder="f.placeholder ?? ''"
							:class="invalid(f.key)"
							:aria-invalid="!!fieldErrors[f.key] || undefined"
							@update:model-value="(v: string) => (values[f.key] = v.trim() || null)"
						/>
						<span v-if="fieldErrors[f.key]" class="text-meta text-vecto-danger-ink">{{
							fieldErrors[f.key]
						}}</span>
					</label>
				</div>
			</div>

			<div class="flex items-center gap-2 border-t border-vecto-line bg-vecto-surface px-4 py-2.5">
				<span class="flex-1" />
				<Button :label="__('Cancel')" @click="open = false" />
				<Button variant="solid" :label="createLabel" :loading="busy" @click="create" />
			</div>
		</div>
	</Dialog>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue"
import { Button, Dialog, Select, TextInput } from "frappe-ui"
import LinkValue from "@/components/list/LinkValue.vue"
import { ApiError, post } from "@/api"
import { errorsByField, type FieldError } from "@/loadEdit"
import { __ } from "@/translate"

const open = defineModel<boolean>("open", { default: false })
export type NewRecordField = {
	key: string
	label: string
	required?: boolean
	wide?: boolean
	type?: "text" | "tel" | "email" | "number" | "date" | "datetime-local"
	placeholder?: string
	link?: { doctype: string; titleField: string }
	options?: readonly string[] // a choice; `initial` picks one when the dialog opens
	initial?: string
}
const props = defineProps<{
	title: string
	subtitle: string
	createLabel: string
	method: string // the create tool, e.g. vecto.api.carrier.create
	fields: NewRecordField[]
	resultKey: string // the created record's ID in the result, e.g. "carrier"
	// The created record's ID and title from the result, when they aren't `resultKey` and the first field (New Quote).
	pick?: (result: Record<string, unknown>) => { name: string; title: string }
}>()
const emit = defineEmits<{ created: [record: { name: string; title: string }] }>()
const fields = computed(() => props.fields)

const values = reactive<Record<string, string | null>>({})
const errors = ref<FieldError[]>([])
const busy = ref(false)
const fieldErrors = computed(() => errorsByField(errors.value))
const otherErrors = computed(() => errors.value.filter((e) => !e.field).map((e) => e.message))

// One key per intended record: a retry of the same contents gets the first result back (ADR-0003).
let pending: { payload: string; key: string } | null = null
function keyFor(payload: string) {
	if (pending?.payload !== payload)
		pending = { payload, key: globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}` }
	return pending.key
}

watch(
	open,
	(isOpen) => {
		if (!isOpen) return
		pending = null
		for (const f of fields.value) values[f.key] = f.initial ?? null
		errors.value = []
	},
	{ immediate: true },
)

function fill(found: Record<string, string | null>) {
	for (const f of fields.value) if (f.key in found) values[f.key] = found[f.key] || null
	errors.value = []
}

function invalid(key: string) {
	return fieldErrors.value[key] ? "rounded-3 ring-1 ring-vecto-danger" : ""
}

type Result = Record<string, unknown> & { ok: boolean }

async function create() {
	if (busy.value) return
	busy.value = true
	errors.value = []
	const args = Object.fromEntries(Object.entries(values).filter(([, v]) => v))
	try {
		// A refused check or commit throws ApiError with the field errors.
		// The check and the commit share one key, so the audit shows them as one (brief 0048).
		const key = keyFor(JSON.stringify(args))
		await post<Result>(props.method, { values: args, dry_run: true, idempotency_key: key })
		const done = await post<Result>(props.method, { values: args, dry_run: false, idempotency_key: key })
		pending = null
		open.value = false
		emit(
			"created",
			props.pick?.(done) ?? {
				name: String(done[props.resultKey]),
				title: String(args[props.fields[0].key]),
			},
		)
	} catch (e) {
		errors.value =
			e instanceof ApiError ? (e.errors as FieldError[]) : [{ code: "ERROR", message: String(e) }]
	} finally {
		busy.value = false
	}
}
</script>
