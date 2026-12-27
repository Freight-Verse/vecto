<template>
	<!-- New Freight Bill (brief 0040 part 2b, boards 205–205c): the carrier's invoice as it reads, entered by hand.
	     Preview checks each line against the load and names another bill from this carrier for the load (205b); a
	     repeated invoice number is refused (205a). Nothing is sent to the carrier. -->
	<WritePreviewDialog
		v-model:open="open"
		method="vecto.api.freight_bill.create"
		:args="args"
		:title="__('New Freight Bill')"
		:subtitle="__('Enter the carrier\'s invoice as it reads. Attach the PDF if you have it.')"
		:confirm-label="__('Enter Freight Bill')"
		:disabled="!ready"
		:label="label"
		:show="show"
		:pin="(r) => ({ bill_date: (r.bill as BillDetail | undefined)?.bill_date ?? undefined })"
		@done="onDone"
		@confirming="onConfirming"
		@settled="onSettled"
	>
		<div class="grid grid-cols-2 gap-3">
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Carrier") }} *</span>
				<LinkValue
					:label="__('Carrier')"
					doctype="Carrier"
					title-field="carrier_name"
					:model-value="carrier"
					:title="carrierTitle"
					@update:model-value="setCarrier"
				/>
			</label>
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Load") }} *</span>
				<LinkValue
					:key="carrier"
					:label="__('Load')"
					doctype="Load Order"
					title-field="load_number"
					:filters="carrier ? { assigned_carrier: carrier } : undefined"
					:model-value="load"
					:title="loadTitle"
					@update:model-value="(v: string, t: string) => ((load = v), (loadTitle = t))"
				/>
				<span v-if="carrierTitle" class="text-label text-vecto-ink-muted">
					{{ __("Only loads with {0} as carrier", [carrierTitle]) }}
				</span>
			</label>
		</div>
		<div class="grid grid-cols-[2fr_1fr_1fr] gap-3">
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Carrier Invoice Number") }} *</span>
				<TextInput v-model="invoice" :placeholder="__('As printed on the invoice')" />
			</label>
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Bill Date") }}</span>
				<DatePicker v-model="billDate" :placeholder="__('Today')" />
			</label>
			<label class="flex flex-col gap-1">
				<span :class="LBL">{{ __("Due Date") }}</span>
				<DatePicker v-model="dueDate" :placeholder="__('From the carrier\'s terms')" />
			</label>
		</div>

		<div class="overflow-clip rounded-4 border border-vecto-line">
			<table class="w-full table-fixed border-collapse">
				<thead>
					<tr>
						<th scope="col" :class="[TH, 'w-[56%]']">{{ __("Charge") }}</th>
						<th scope="col" :class="[TH, 'text-right']">{{ __("Amount") }}</th>
						<th scope="col" :class="[TH, 'w-24']">
							<span class="sr-only">{{ __("Remove") }}</span>
						</th>
					</tr>
				</thead>
				<tbody>
					<tr v-for="(line, i) in lines" :key="i">
						<td :class="TD">
							<Select
								v-model="line.charge"
								:options="chargeOptions"
								:placeholder="__('Pick a charge')"
								:aria-label="__('Charge, line {0}', [i + 1])"
							/>
						</td>
						<td :class="TD">
							<TextInput
								v-model="line.billed"
								inputmode="decimal"
								class="text-right [&_input]:text-right"
								:aria-label="__('Amount, line {0}', [i + 1])"
							/>
						</td>
						<td :class="TD" class="text-right">
							<Button
								variant="ghost"
								:label="__('Remove')"
								:disabled="lines.length === 1"
								@click="lines.splice(i, 1)"
							/>
						</td>
					</tr>
					<tr>
						<td :class="TD">
							<Button
								:label="__('Add Charge')"
								@click="lines.push({ charge: '', billed: '' })"
							/>
						</td>
						<td :class="TD" class="text-right font-semibold tabular-nums">
							{{ __("Total {0}", [formatAmount(linesTotal(lines), currency)]) }}
						</td>
						<td :class="TD" />
					</tr>
				</tbody>
			</table>
		</div>
		<div v-if="codesError" class="text-meta text-vecto-danger-ink" role="alert">
			{{ __("Charge codes couldn't load.") }} {{ codesError }}
		</div>

		<label class="flex w-48 flex-col gap-1">
			<span :class="LBL">{{ __("Tax") }}</span>
			<TextInput v-model="tax" inputmode="decimal" :placeholder="__('As on the invoice, if any')" />
		</label>

		<div
			class="flex items-center gap-2 rounded-4 border border-dashed border-vecto-line px-2.5 py-2 text-meta text-vecto-ink-muted"
		>
			<VIcon name="upload" :size="14" />
			<a
				v-if="attachment"
				:href="attachment"
				target="_blank"
				rel="noopener"
				class="min-w-0 flex-1 truncate text-vecto-ink hover:underline"
				>{{ attachment.split("/").pop() }}</a
			>
			<span v-else class="flex-1">{{ __("The carrier's PDF · optional") }}</span>
			<Button v-if="attachment" variant="ghost" :label="__('Remove PDF')" @click="discardUpload" />
			<FileUploader
				v-else-if="load"
				:key="load"
				:private="true"
				:file-types="INVOICE_FILE_TYPES"
				:validate-file="checkInvoiceFile"
				@success="onUploaded"
				@failure="onUploadFailed"
			>
				<template #default="{ openFileSelector, uploading, progress }">
					<UploadState :on="uploading" @change="(v: boolean) => (uploadingPdf = v)" />
					<Button
						:label="uploading ? __('Uploading {0}%', [progress]) : __('Attach PDF')"
						:loading="uploading"
						@click="openFileSelector"
					/>
				</template>
			</FileUploader>
			<span v-else>{{ __("Pick the load first") }}</span>
		</div>
		<p v-if="uploadError" role="alert" class="-mt-1 text-meta text-vecto-danger-ink">{{ uploadError }}</p>

		<template #preview="{ result }">
			<BillLinesPreview v-if="result?.bill" :bill="result.bill as BillDetail" />
			<!-- Board 205b: another bill from this carrier for the load is a warning, not a refusal. -->
			<div
				v-if="(result?.other_bills as string[] | undefined)?.length"
				role="status"
				class="rounded-4 bg-vecto-warning-tint px-3 py-2.5 text-vecto-warning-ink"
			>
				<b>{{ __("This load already has a bill from this carrier.") }}</b>
				{{ (result?.other_bills as string[]).join(", ") }}
				{{ __("Enter this one only if it's a separate invoice, such as a later charge.") }}
			</div>
		</template>
	</WritePreviewDialog>
</template>

<script setup lang="ts">
import { computed, defineComponent, onUnmounted, ref, watch } from "vue"
import { Button, DatePicker, FileUploader, Select, TextInput } from "frappe-ui"
import BillLinesPreview from "@/components/billing/BillLinesPreview.vue"
import LinkValue from "@/components/list/LinkValue.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import VIcon from "@/components/VIcon.vue"
import { ApiError, get, post } from "@/api"
import { formatAmount } from "@/list/format"
import {
	FUEL,
	LINEHAUL,
	linesToSend,
	linesTotal,
	type BillDetail,
	type DraftLine,
} from "@/modules/freightBills"
import { useSession } from "@/stores/session"
import { __ } from "@/translate"
import type { WriteResult } from "@/writeFlow"

const emit = defineEmits<{ created: [bill: { name: string; bill_number: string }] }>()
const open = defineModel<boolean>("open", { default: false })

const LBL = "text-meta font-medium text-vecto-ink-secondary"
const TH =
	"border-b border-vecto-line bg-vecto-surface px-2.5 py-1.75 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "border-b border-vecto-line px-2.5 py-1.5 [tr:last-child>&]:border-b-0"

const session = useSession()
// A bill is in its load's currency (no conversion): amounts read in it once a load is picked, the site's until then.
const loadCurrency = ref<string | null>(null)
const currency = computed(() => loadCurrency.value ?? session.boot?.currency ?? null)

const carrier = ref("")
const carrierTitle = ref("")
const load = ref("")
const loadTitle = ref("")
const invoice = ref("")
const billDate = ref("")
const dueDate = ref("")
const tax = ref("") // the tax on the carrier's invoice; blank is none
const attachment = ref("")
// The File this dialog uploaded: discarding the PDF deletes it, so a wrong invoice isn't left behind.
let uploaded: string | null = null
const uploadError = ref("") // why the last file couldn't be attached
// Once Confirm was sent, the bill may exist with this PDF: keep the file unless the server refused the bill.
let keepUpload = false
function onConfirming() {
	keepUpload = true
}
function onSettled(error: Error | null) {
	// Only the server's own answer (ok false, with its result) says nothing was saved; a gateway error doesn't.
	if (error instanceof ApiError && error.result) keepUpload = false
}
const lines = ref<DraftLine[]>([])
let currencyTicket = 0 // a slower answer for a load no longer picked is dropped
watch(load, async (name) => {
	const mine = ++currencyTicket
	loadCurrency.value = null
	discardUpload() // a PDF picked for one load is never sent with another
	if (!name) return
	try {
		const got = await get<{ currency?: string | null }>("frappe.client.get_value", {
			doctype: "Load Order",
			filters: name,
			fieldname: "currency",
		})
		if (mine === currencyTicket) loadCurrency.value = got?.currency ?? null
	} catch {
		// The preview still names the bill's currency from the server.
	}
})
const codes = ref<{ name: string; accessorial_name: string }[]>([])
const codesError = ref("")

const chargeOptions = computed(() => [
	{ label: __("Linehaul"), value: LINEHAUL },
	{ label: __("Fuel Surcharge"), value: FUEL },
	...codes.value.map((c) => ({ label: c.accessorial_name, value: c.name })),
])

function setCarrier(value: string, title: string) {
	if (value === carrier.value) return
	carrier.value = value
	carrierTitle.value = title
	load.value = "" // a load is picked among this carrier's
	loadTitle.value = ""
}

// Each time it opens: fresh inputs and the active charge codes.
watch(
	open,
	async (isOpen) => {
		// Closed without a bill: the PDF uploaded for it is deleted, not left behind.
		if (!isOpen) return keepUpload ? undefined : discardUpload()
		carrier.value = carrierTitle.value = load.value = loadTitle.value = ""
		invoice.value = dueDate.value = tax.value = attachment.value = uploadError.value = ""
		uploaded = null
		keepUpload = false
		billDate.value = "" // left blank, the server dates it today on the site (not the browser's or UTC)
		lines.value = [
			{ charge: LINEHAUL, billed: "" },
			{ charge: FUEL, billed: "" },
		]
		codesError.value = ""
		try {
			const got = await get<{
				codes: { name: string; accessorial_name: string; is_active?: boolean }[]
			}>("vecto.api.charge.search")
			codes.value = got.codes
		} catch (e) {
			codesError.value = String((e as Error).message || e)
		}
	},
	{ immediate: true },
)

const sent = computed(() => linesToSend(lines.value))
// Preview waits for a PDF still uploading: its arguments are taken at Preview, without the file otherwise.
const uploadingPdf = ref(false)
const UploadState = defineComponent({
	props: { on: Boolean },
	emits: ["change"],
	setup(p, { emit: send }) {
		watch(
			() => p.on,
			(v) => send("change", v),
			{ immediate: true },
		)
		onUnmounted(() => send("change", false))
		return () => null
	},
})
const ready = computed(
	() =>
		!!carrier.value &&
		!!load.value &&
		!!invoice.value.trim() &&
		sent.value.length > 0 &&
		!uploadingPdf.value,
)
const args = computed(() => ({
	carrier: carrier.value,
	load: load.value,
	carrier_invoice: invoice.value.trim(),
	bill_date: billDate.value || undefined,
	due_date: dueDate.value || undefined,
	tax: tax.value.trim() || undefined, // the server reads the amount and refuses one that isn't
	attachment: attachment.value || undefined,
	lines: sent.value,
}))

const LABELS: Record<string, string> = {
	bill_number: __("Freight Bill"),
	carrier: __("Carrier"),
	load_order: __("Load"),
	carrier_invoice: __("Carrier Invoice"),
	bill_date: __("Bill Date"),
	due_date: __("Due Date"),
	status: __("Status"),
	billed_total: __("Billed"),
	agreed_total: __("Agreed"),
	approved_total: __("To Approve"),
	tax: __("Tax"),
	payable_total: __("To Pay"),
	audit: __("Audit"),
}
function label(field: string) {
	return LABELS[field] ?? field
}
function show(field: string, value: unknown) {
	if (value === null || value === undefined || value === "") return "—"
	if (field === "carrier") return carrierTitle.value || String(value)
	if (field === "load_order") return loadTitle.value || String(value)
	if (field.endsWith("_total")) return formatAmount(Number(value), currency.value)
	return String(value)
}

function discardUpload() {
	const name = uploaded
	uploaded = null
	attachment.value = ""
	if (name) post("frappe.client.delete", { doctype: "File", name }).catch(() => undefined)
}
// The PDF is uploaded private and unattached (only its uploader reads it); saving the bill moves it onto the bill, so
// only bill readers see it. An upload that finishes after the dialog closed is deleted, not used.
// The carrier's invoice is a PDF or a scan of it (the server refuses anything else, services/freight_bill.py).
const INVOICE_FILE_TYPES = [".pdf", ".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"]
function checkInvoiceFile(file: File) {
	uploadError.value = ""
	const name = file.name.toLowerCase()
	return INVOICE_FILE_TYPES.some((t) => name.endsWith(t))
		? null
		: __("Attach the carrier's invoice as a PDF or an image.")
}
// A refused file type comes back as the check's own sentence; a failed upload as an error.
function onUploadFailed(error: unknown) {
	if (typeof error === "string") uploadError.value = error
	else
		uploadError.value =
			error instanceof Error && error.message
				? __("Couldn't attach the file: {0}", [error.message])
				: __("Couldn't attach the file. Try again.")
}
function onUploaded(file: { name?: string; file_url: string }) {
	uploadError.value = ""
	if (!open.value) {
		if (file.name)
			post("frappe.client.delete", { doctype: "File", name: file.name }).catch(() => undefined)
		return
	}
	uploaded = file.name ?? null
	attachment.value = file.file_url
}

function onDone(result: WriteResult) {
	const bill = result.bill as BillDetail | undefined
	if (bill?.name) uploaded = null // the bill keeps its PDF: closing the dialog now deletes nothing
	if (bill) emit("created", { name: bill.name, bill_number: bill.bill_number })
}
</script>
