<template>
	<!-- New Load (canvas boards 39 and 40, brief 0016): a short dialog; Vecto assigns the number and the load starts as
	     a Draft. Create checks with a dry run, then creates once with one idempotency key. -->
	<Dialog v-model:open="open" size="2xl" bare>
		<div class="flex max-h-[calc(100vh-48px)] flex-col text-shell">
			<div class="flex items-start gap-2.5 border-b border-vecto-line px-4 pb-3 pt-3.5">
				<div class="min-w-0 flex-1">
					<Dialog.Title class="text-[15px] font-semibold tracking-[-0.01em]">
						{{ __("New Load") }}
					</Dialog.Title>
					<div class="mt-0.5 text-meta text-vecto-ink-muted">
						{{
							__(
								"The load number is assigned when you create it. Add stops, rates and documents on the full form.",
							)
						}}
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
				<!-- The chosen customer's credit (brief 0021): warn only, the load can still be created. -->
				<div
					v-if="creditWarning"
					role="status"
					class="rounded-3 bg-vecto-warning-tint px-2.5 py-2 text-vecto-warning-ink"
				>
					{{ creditWarning }}
				</div>
				<div
					v-if="errorList.length"
					role="alert"
					class="rounded-3 bg-vecto-danger-tint px-2.5 py-2 text-vecto-danger-ink"
				>
					{{
						errorList.length === 1
							? __("1 field needs attention before the load can be created.")
							: __("{0} fields need attention before the load can be created.", [
									errorList.length,
								])
					}}
					<div v-for="(m, i) in otherErrors" :key="i">{{ m }}</div>
				</div>
				<div class="grid grid-cols-2 gap-x-3.5 gap-y-3">
					<label v-for="f in FIELDS" :key="f.key" class="flex min-w-0 flex-col gap-0.75">
						<span class="text-meta text-vecto-ink-muted">
							{{ f.label }}<span v-if="f.required" class="text-vecto-danger-ink"> *</span>
						</span>
						<LinkValue
							v-if="f.link"
							:label="f.label"
							:doctype="f.link.doctype"
							:title-field="f.link.titleField"
							:filters="f.link.filters"
							:model-value="String(values[f.key] ?? '')"
							:title="
								f.key === 'shipper' && values.shipper === shipper?.name
									? shipper?.title
									: undefined
							"
							:class="invalid(f.key)"
							@update:model-value="(v) => (values[f.key] = v || null)"
						/>
						<TabButtons
							v-else-if="f.key === 'load_type'"
							:model-value="String(values.load_type ?? '')"
							:options="LOAD_TYPES"
							:aria-label="f.label"
							@update:model-value="(v) => (values.load_type = String(v))"
						/>
						<DatePicker
							v-else-if="f.date"
							:model-value="String(values[f.key] ?? '')"
							:placeholder="__('Choose a date')"
							:class="invalid(f.key)"
							@update:model-value="(v: string) => (values[f.key] = v || null)"
						/>
						<TextInput
							v-else
							:model-value="values[f.key] ?? ''"
							:type="f.number ? 'number' : 'text'"
							:placeholder="f.number ? '0' : ''"
							:class="invalid(f.key)"
							:aria-invalid="!!fieldErrors[f.key] || undefined"
							@update:model-value="
								(v: string | number) => (values[f.key] = v === '' ? null : v)
							"
						/>
						<span v-if="fieldErrors[f.key]" class="text-meta text-vecto-danger-ink">{{
							fieldErrors[f.key]
						}}</span>
					</label>
				</div>
			</div>

			<div class="flex items-center gap-2 border-t border-vecto-line bg-vecto-surface px-4 py-2.5">
				<Button
					variant="ghost"
					:label="__('Open Full Form')"
					:disabled="busy"
					@click="create(true)"
				/>
				<span class="flex-1" />
				<Button :label="__('Cancel')" @click="open = false" />
				<Button variant="solid" :label="__('Create Load')" :loading="busy" @click="create(false)" />
			</div>
		</div>
	</Dialog>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue"
import { Button, DatePicker, Dialog, TabButtons, TextInput, toast } from "frappe-ui"
import LinkValue from "@/components/list/LinkValue.vue"
import { ApiError, get, post } from "@/api"
import { creditWarningText } from "@/modules/customers"
import type { CustomerCredit } from "@/types"
import { uomSymbol } from "@/list/format"
import { errorsByField, type FieldError } from "@/loadEdit"
import { useSession } from "@/stores/session"
import { asOptions, loadTypes } from "@/vocabulary"
import { __ } from "@/translate"

const open = defineModel<boolean>("open", { default: false })
// Opened from a customer (brief 0021): the dialog starts with that customer chosen.
const props = defineProps<{ shipper?: { name: string; title: string } | null }>()
const emit = defineEmits<{ created: [load: { load: string; load_number: string }, openForm: boolean] }>()

const session = useSession()
const LOAD_TYPES = asOptions(loadTypes())
type Field = {
	key: string
	label: string
	required?: boolean
	link?: { doctype: string; titleField: string; filters?: Record<string, unknown> }
	date?: boolean
	number?: boolean
}
const weightUnit = uomSymbol(session.boot?.default_weight_uom)
const FIELDS: Field[] = [
	{
		key: "shipper",
		label: __("Customer"),
		required: true,
		link: { doctype: "Shipper", titleField: "shipper_name" },
	},
	{ key: "load_type", label: __("Load Type") },
	{
		key: "origin",
		label: __("Origin"),
		required: true,
		link: { doctype: "TMS Location", titleField: "location_name" },
	},
	{
		key: "destination",
		label: __("Destination"),
		required: true,
		link: { doctype: "TMS Location", titleField: "location_name" },
	},
	{ key: "pickup_date", label: __("Pickup Date"), date: true },
	{ key: "delivery_date", label: __("Delivery Date"), date: true },
	{
		key: "commodity",
		label: __("Commodity"),
		link: { doctype: "Commodity", titleField: "commodity_name" },
	},
	{ key: "weight", label: weightUnit ? __("Weight ({0})", [weightUnit]) : __("Weight"), number: true },
	{ key: "po_number", label: __("PO Number") },
	{ key: "sell_rate", label: __("Sell Rate"), number: true },
	// Empty: the customer's billing currency, else the site's (brief 0018).
	{
		key: "currency",
		label: __("Currency"),
		link: { doctype: "Currency", titleField: "currency_name", filters: { enabled: 1 } },
	},
]

const values = reactive<Record<string, string | number | null>>({})
const errors = ref<FieldError[]>([])
const busy = ref(false)
const fieldErrors = computed(() => errorsByField(errors.value))
const otherErrors = computed(() => errors.value.filter((e) => !e.field).map((e) => e.message))
const errorList = computed(() => errors.value)

// One key per intended load: a retry of the same form contents reuses it, so if the server created the load but
// the answer was lost, the retry gets the first result back instead of a second load (ADR-0003).
let pending: { payload: string; key: string } | null = null
// Each opening or closing starts a new attempt: a preview that comes back after Cancel creates nothing, and a create
// sent before it doesn't close or clear a form opened since.
let attempt = 0
watch(open, () => attempt++)
function keyFor(payload: string) {
	if (pending?.payload !== payload)
		pending = { payload, key: globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}` }
	return pending.key
}

// A fresh form each time it opens.
watch(
	open,
	(isOpen) => {
		if (!isOpen) return
		pending = null
		// Load Type starts on the first configured option, as the canvas shows one chosen.
		for (const f of FIELDS) values[f.key] = f.key === "load_type" ? (loadTypes()[0] ?? null) : null
		if (props.shipper) values.shipper = props.shipper.name
		errors.value = []
	},
	{ immediate: true },
)

// Credit of the chosen customer; a customer the user can't read simply shows no warning.
const credit = ref<CustomerCredit | null>(null)
const creditWarning = computed(() => creditWarningText(credit.value))
// Fetched on every opening too: the same customer may be over its limit after the last load.
watch(
	() => [open.value, values.shipper] as const,
	async ([isOpen, shipper]) => {
		credit.value = null
		if (!shipper || !isOpen) return
		try {
			const result = await get<CustomerCredit>("vecto.api.customer.credit", { customer_id: shipper })
			if (values.shipper === shipper) credit.value = result
		} catch {
			/* the warning is a convenience */
		}
	},
	{ immediate: true },
)

function invalid(key: string) {
	return fieldErrors.value[key] ? "rounded-3 ring-1 ring-vecto-danger" : ""
}

type CreateResult = { ok: boolean; load: string; load_number: string; warnings?: { message: string }[] }

async function create(openForm: boolean) {
	if (busy.value) return
	busy.value = true
	errors.value = []
	const args = Object.fromEntries(Object.entries(values).filter(([, v]) => v !== null && v !== ""))
	const mine = attempt
	try {
		// The check and the commit share one key, so the audit shows them as one (brief 0048).
		const key = keyFor(JSON.stringify(args))
		await post<CreateResult>("vecto.api.load.create", { ...args, dry_run: true, idempotency_key: key })
		if (mine !== attempt) return // cancelled while the preview ran: nothing is created
		const created = await post<CreateResult>("vecto.api.load.create", {
			...args,
			dry_run: false,
			idempotency_key: key,
		})
		pending = null
		if (mine !== attempt) {
			// Closed while it was being created: it was created, so say so, but leave any new form alone.
			emit("created", { load: created.load, load_number: created.load_number }, false)
			return
		}
		open.value = false
		// Warn only (brief 0035): a pickup or delivery day when the facility is closed.
		for (const w of created.warnings ?? []) toast.warning(w.message)
		emit("created", { load: created.load, load_number: created.load_number }, openForm)
	} catch (e) {
		if (mine === attempt)
			errors.value =
				e instanceof ApiError ? (e.errors as FieldError[]) : [{ code: "ERROR", message: String(e) }]
	} finally {
		busy.value = false
	}
}
</script>
