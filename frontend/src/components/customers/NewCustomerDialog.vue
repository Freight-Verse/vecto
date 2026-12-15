<template>
	<!-- New Customer (brief 0021): a short dialog; contacts, addresses and credit go on the full form. Create checks with
	     a dry run, then creates once with one idempotency key, as New Load does. -->
	<Dialog v-model:open="open" size="xl" bare>
		<div class="flex max-h-[calc(100vh-48px)] flex-col text-shell">
			<div class="flex items-start gap-2.5 border-b border-vecto-line px-4 pb-3 pt-3.5">
				<div class="min-w-0 flex-1">
					<Dialog.Title class="text-[15px] font-semibold tracking-[-0.01em]">
						{{ __("New Customer") }}
					</Dialog.Title>
					<div class="mt-0.5 text-meta text-vecto-ink-muted">
						{{ __("Add contacts, shipping addresses and credit on the customer's form.") }}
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
					{{ __("Check the fields below before the customer can be created.") }}
					<div v-for="(m, i) in otherErrors" :key="i">{{ m }}</div>
				</div>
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
				<Button variant="solid" :label="__('Create Customer')" :loading="busy" @click="create" />
			</div>
		</div>
	</Dialog>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue"
import { Button, Dialog, TextInput } from "frappe-ui"
import LinkValue from "@/components/list/LinkValue.vue"
import { ApiError, post } from "@/api"
import { errorsByField, type FieldError } from "@/loadEdit"
import { useSession } from "@/stores/session"
import { __ } from "@/translate"

const open = defineModel<boolean>("open", { default: false })
const emit = defineEmits<{ created: [customer: { customer: string; shipper_name: string }] }>()
const session = useSession()

type Field = {
	key: string
	label: string
	required?: boolean
	wide?: boolean
	type?: "text" | "tel" | "email"
	placeholder?: string
	link?: { doctype: string; titleField: string }
}
// Payment terms belong to finance (brief 0021): others set them later on the form, if at all.
const fields = computed<Field[]>(() => [
	{ key: "shipper_name", label: __("Customer Name"), required: true, wide: true },
	{ key: "customer_code", label: __("Code") },
	{ key: "phone", label: __("Phone"), type: "tel", placeholder: "+1-214-555-0100" },
	{ key: "email", label: __("Email"), type: "email" },
	...(session.boot?.can_edit_credit
		? [
				{
					key: "payment_terms",
					label: __("Payment Terms"),
					link: { doctype: "Payment Terms Template", titleField: "template_name" },
				},
			]
		: []),
])

const values = reactive<Record<string, string | null>>({})
const errors = ref<FieldError[]>([])
const busy = ref(false)
const fieldErrors = computed(() => errorsByField(errors.value))
const otherErrors = computed(() => errors.value.filter((e) => !e.field).map((e) => e.message))

// One key per intended customer: a retry of the same contents gets the first result back (ADR-0003).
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
		for (const f of fields.value) values[f.key] = null
		errors.value = []
	},
	{ immediate: true },
)

function invalid(key: string) {
	return fieldErrors.value[key] ? "rounded-3 ring-1 ring-vecto-danger" : ""
}

type Result = { ok: boolean; customer: string }

async function create() {
	if (busy.value) return
	busy.value = true
	errors.value = []
	const args = Object.fromEntries(Object.entries(values).filter(([, v]) => v))
	try {
		// A refused check or commit throws ApiError with the field errors.
		await post<Result>("vecto.api.customer.create", { values: args, dry_run: true })
		const done = await post<Result>("vecto.api.customer.create", {
			values: args,
			dry_run: false,
			idempotency_key: keyFor(JSON.stringify(args)),
		})
		pending = null
		open.value = false
		emit("created", { customer: done.customer, shipper_name: String(args.shipper_name) })
	} catch (e) {
		errors.value =
			e instanceof ApiError ? (e.errors as FieldError[]) : [{ code: "ERROR", message: String(e) }]
	} finally {
		busy.value = false
	}
}
</script>
