<template>
	<!-- Customer Form (brief 0021, canvas boards 46, 47, 113): tabs in the URL, a credit banner, Save with a preview,
	     and the right rail. Tabs, sections and rail cards have stable IDs (ADR-0010). -->
	<div class="relative flex h-full min-h-0 flex-col bg-vecto-paper text-shell">
		<Teleport defer to="#page-crumb-extra">
			<ToneBadge v-if="customer" :label="creditBadge.label" :tone="creditBadge.tone" />
			<span v-if="dirty" class="ml-1 flex items-center gap-1.25 text-label text-vecto-ink-muted">
				<span class="size-1.5 rounded-full bg-vecto-warning" aria-hidden="true" />
				{{ __("Unsaved changes") }}
			</span>
		</Teleport>
		<Teleport defer to="#page-actions">
			<template v-if="customer">
				<Button
					v-if="session.boot?.can_create_load"
					:label="__('New Load')"
					@click="newLoadOpen = true"
				/>
				<Dropdown :options="moreActions" placement="right">
					<Button
						variant="ghost"
						icon="lucide-more-horizontal"
						:aria-label="__('More Actions')"
						:tooltip="__('More Actions')"
					/>
				</Dropdown>
				<Button
					v-if="overlayRail"
					variant="ghost"
					icon="lucide-panel-right"
					:aria-label="__('Customer Summary')"
					:tooltip="__('Customer Summary')"
					:aria-pressed="railOpen"
					@click="railOpen = !railOpen"
				/>
				<Button
					v-if="customer.editable"
					variant="solid"
					:label="__('Save')"
					:tooltip="__('Save (⌘S)')"
					:disabled="!dirty"
					:loading="save.state.busy && save.state.step === 'idle'"
					@click="startSave"
				/>
			</template>
		</Teleport>
		<NewLoadDialog
			v-if="customer && session.boot?.can_create_load"
			v-model:open="newLoadOpen"
			:shipper="{ name: customer.name, title: customer.shipper_name }"
			@created="onLoadCreated"
		/>

		<ErrorState v-if="error" :error="error" class="m-4" />
		<div v-else-if="!customer" class="flex flex-col gap-3 p-4" aria-busy="true">
			<div class="h-9 w-72 animate-pulse rounded-3 bg-vecto-line" />
			<div class="h-40 animate-pulse rounded-4 bg-vecto-line" />
			<div class="h-24 animate-pulse rounded-4 bg-vecto-line" />
		</div>
		<template v-else>
			<!-- At the warning percent (board 46): warn only, nothing is blocked. -->
			<div
				v-if="creditWarning"
				role="status"
				data-part="vecto.customer.form.credit_banner"
				class="flex shrink-0 items-center gap-2.5 border-b border-vecto-line bg-vecto-warning-tint px-4 py-2 text-vecto-warning-ink"
			>
				<span class="flex-1">{{ creditWarning }}</span>
				<Button v-if="tab !== 'credit'" :label="__('Review Credit')" @click="tab = 'credit'" />
			</div>
			<Tabs v-model="tab" class="flex min-h-0 flex-1 flex-col">
				<TabList
					:aria-label="__('Form Sections')"
					class="h-9 shrink-0 !gap-4.5 border-b border-vecto-line bg-vecto-raised px-4 [&>div]:!h-0.5 [&>div]:!bg-vecto-ink"
				>
					<TabTrigger
						v-for="t in TABS"
						:key="t.value"
						:value="t.value"
						:data-part="t.part"
						class="h-9 !px-0.5 [&>span]:!h-full"
					>
						{{ t.label }}
					</TabTrigger>
				</TabList>
				<div class="flex min-h-0 flex-1 overflow-auto">
					<div class="flex min-w-0 flex-1 flex-col gap-3 px-4 py-3.5">
						<div
							v-if="save.state.conflict"
							role="alert"
							class="flex items-center gap-2.5 rounded-4 bg-vecto-warning-tint px-3 py-2.5 text-vecto-warning-ink"
						>
							<span class="lucide-triangle-alert size-4 shrink-0" aria-hidden="true" />
							<span class="flex-1">
								{{
									__(
										"{0} was changed by someone else after you opened it. Nothing was saved and your edits are kept.",
										[customer.shipper_name],
									)
								}}
							</span>
							<Button :label="__('Load Latest')" @click="loadLatest" />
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
						<TabPanel value="details" class="flex flex-col gap-3 [&[hidden]]:hidden">
							<CustomerDetailsTab
								v-model:draft="draft"
								:customer="customer"
								:field-errors="fieldErrors"
							/>
						</TabPanel>
						<TabPanel value="contacts" class="flex flex-col gap-3 [&[hidden]]:hidden">
							<EditableRows
								part="vecto.customer.form.contacts.table"
								:title="__('Contacts')"
								:add-label="__('Add Contact')"
								:empty="__('No contacts yet.')"
								:columns="CONTACT_COLUMNS"
								:rows="draft?.contacts ?? null"
								:saved="customer.contacts"
								:row-errors="rowErrors('contacts')"
								@add="draft?.contacts.push(newContact())"
								@remove="(i) => draft?.contacts.splice(i, 1)"
							/>
						</TabPanel>
						<TabPanel value="addresses" class="flex flex-col gap-3 [&[hidden]]:hidden">
							<EditableRows
								part="vecto.customer.form.addresses.table"
								:title="__('Shipping Addresses')"
								:add-label="__('Add Address')"
								:empty="__('No shipping addresses yet.')"
								:columns="ADDRESS_COLUMNS"
								:rows="draft?.shipping_addresses ?? null"
								:saved="customer.shipping_addresses"
								:row-errors="rowErrors('shipping_addresses')"
								:error="fieldErrors.shipping_addresses"
								@add="draft?.shipping_addresses.push(newAddress())"
								@remove="(i) => draft?.shipping_addresses.splice(i, 1)"
								@check="setDefault"
							/>
						</TabPanel>
						<TabPanel value="credit" class="flex flex-col gap-3 [&[hidden]]:hidden">
							<CustomerCreditTab
								v-model:draft="draft"
								:credit="customer.credit"
								:payment-terms="customer.payment_terms"
								:editable="customer.editable && customer.can_edit_credit"
								:field-errors="fieldErrors"
							/>
						</TabPanel>
						<TabPanel value="loads" class="flex flex-col gap-3 [&[hidden]]:hidden">
							<section
								data-part="vecto.customer.form.loads.recent"
								class="overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
								aria-labelledby="customer-loads"
							>
								<div class="flex items-center justify-between px-3.5 py-2.5">
									<h2 id="customer-loads" class="font-semibold">
										{{ __("Recent Loads") }}
									</h2>
									<Button
										variant="ghost"
										:label="__('Open in Loads')"
										@click="openInLoads"
									/>
								</div>
								<table class="w-full table-fixed border-separate border-spacing-0">
									<thead>
										<tr>
											<th scope="col" :class="TH" class="w-[16%]">
												{{ __("Load Number") }}
											</th>
											<th scope="col" :class="TH" class="w-[18%]">
												{{ __("Status") }}
											</th>
											<th scope="col" :class="TH" class="w-[36%]">{{ __("Lane") }}</th>
											<th scope="col" :class="TH" class="w-[16%]">
												{{ __("Pickup") }}
											</th>
											<th scope="col" :class="TH" class="w-[14%] text-right">
												{{ __("Sell") }}
											</th>
										</tr>
									</thead>
									<tbody>
										<tr v-for="l in customer.recent_loads" :key="l.name">
											<td :class="TD" class="font-mono font-medium">
												<RouterLink
													:to="{ name: 'load', params: { loadRef: l.load_number } }"
													class="hover:underline"
													>{{ l.load_number }}</RouterLink
												>
											</td>
											<td :class="TD"><StatusBadge :status="l.status" /></td>
											<td :class="TD">
												{{ l.origin_title }} → {{ l.destination_title }}
											</td>
											<td :class="TD">{{ formatDay(l.pickup_date) }}</td>
											<td :class="TD" class="text-right tabular-nums">
												{{ formatMoney(l.total_sell, l.currency) }}
											</td>
										</tr>
										<tr v-if="!customer.recent_loads.length">
											<td :class="TD" colspan="5" class="text-vecto-ink-muted">
												{{ __("No loads for this customer yet.") }}
											</td>
										</tr>
									</tbody>
								</table>
							</section>
						</TabPanel>
					</div>
					<CustomerRail
						v-if="!overlayRail || railOpen"
						:customer="customer"
						:overlay="overlayRail"
					/>
				</div>
			</Tabs>
		</template>

		<SavePreviewDialog
			:open="save.state.step === 'preview'"
			:title="__('Save {0}', [customer?.shipper_name || ''])"
			:rows="diffRows"
			:busy="save.state.busy"
			@back="save.reset()"
			@confirm="confirmSave"
		/>
	</div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue"
import {
	onBeforeRouteLeave,
	onBeforeRouteUpdate,
	RouterLink,
	useRouter,
	type RouteLocationNormalized,
} from "vue-router"
import { Button, dialog, Dropdown, TabList, TabPanel, Tabs, TabTrigger, toast } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import StatusBadge from "@/components/StatusBadge.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import SavePreviewDialog, { type DiffRow } from "@/components/form/SavePreviewDialog.vue"
import CustomerCreditTab from "@/components/customers/CustomerCreditTab.vue"
import CustomerDetailsTab from "@/components/customers/CustomerDetailsTab.vue"
import CustomerRail from "@/components/customers/CustomerRail.vue"
import EditableRows, { type RowColumn } from "@/components/customers/EditableRows.vue"
import NewLoadDialog from "@/components/loads/NewLoadDialog.vue"
import { ApiError, get } from "@/api"
import {
	createCustomerSave,
	customerChanges,
	customerDraft,
	newAddress,
	newContact,
	type CustomerDraft,
} from "@/customerEdit"
import { errorsByField, type PreviewChange } from "@/loadEdit"
import { formatDay, formatMoney } from "@/list/format"
import { CREDIT, creditWarningText } from "@/modules/customers"
import { useSession } from "@/stores/session"
import { __ } from "@/translate"
import type { CustomerDetail } from "@/types"
import { OVERLAY_PANELS_BELOW, useBelow } from "@/viewport"

const props = defineProps<{ customerId: string; tab?: string }>()
const TABS = [
	{ value: "details", label: __("Details"), part: "vecto.customer.form.details" },
	{ value: "contacts", label: __("Contacts"), part: "vecto.customer.form.contacts" },
	{ value: "addresses", label: __("Shipping Addresses"), part: "vecto.customer.form.addresses" },
	{ value: "credit", label: __("Credit and Terms"), part: "vecto.customer.form.credit" },
	{ value: "loads", label: __("Loads"), part: "vecto.customer.form.loads" },
]
const CONTACT_COLUMNS: RowColumn[] = [
	{ key: "contact_name", label: __("Name"), width: "26%", required: true, strong: true },
	{ key: "role", label: __("Role"), width: "22%" },
	{ key: "phone", label: __("Phone"), width: "22%", type: "tel" },
	{ key: "email", label: __("Email"), width: "30%", type: "email" },
]
const ADDRESS_COLUMNS: RowColumn[] = [
	{ key: "label", label: __("Label"), width: "22%", strong: true },
	{ key: "address_line_1", label: __("Address"), width: "34%", required: true },
	{ key: "city", label: __("City"), width: "16%" },
	{ key: "state", label: __("State"), width: "8%" },
	{ key: "zip", label: __("ZIP"), width: "10%" },
	{ key: "is_default", label: __("Default"), width: "10%", kind: "check" },
]
const TH =
	"h-row border-y border-vecto-line bg-vecto-surface px-2.5 py-0 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "h-row truncate border-b border-vecto-line px-2.5 py-0 [tr:last-child>&]:border-b-0"

const session = useSession()
const router = useRouter()
const tabFromUrl = (value?: string) => (TABS.some((t) => t.value === value) ? value! : "details")
const tab = ref(tabFromUrl(props.tab))
const customer = ref<CustomerDetail | null>(null)
const error = ref<ApiError | null>(null)
const overlayRail = useBelow(OVERLAY_PANELS_BELOW)
const railOpen = ref(false)
const newLoadOpen = ref(false)

const creditBadge = computed(() => CREDIT[customer.value?.credit.status ?? "none"])
const creditWarning = computed(() => (customer.value ? creditWarningText(customer.value.credit) : ""))

async function fetchCustomer(keepEdits = false) {
	error.value = null
	try {
		const fresh = await get<CustomerDetail>("vecto.api.customer.get", { customer_id: props.customerId })
		resetDraft(fresh, keepEdits)
		customer.value = fresh
	} catch (e) {
		error.value = e as ApiError
	}
}

const moreActions = computed(() => [
	{
		label: __("Open in Desk"),
		icon: "lucide-external-link",
		onClick: () => customer.value && (window.location.href = `/app/shipper/${customer.value.name}`),
	},
])

function openInLoads() {
	if (!customer.value) return
	router.push({
		name: "loads",
		query: { customer: customer.value.name, customer_title: customer.value.shipper_name },
	})
}

function onLoadCreated(created: { load: string; load_number: string }, openForm: boolean) {
	if (openForm) router.push({ name: "load", params: { loadRef: created.load_number } })
	else {
		toast.success(__("{0} created as Draft", [created.load_number]))
		fetchCustomer(true)
	}
}

// --- editing -----------------------------------------------------------------------------------------------
const original = ref<CustomerDraft | null>(null)
const draft = ref<CustomerDraft | null>(null)
const save = ref(createCustomerSave(props.customerId))
const changes = computed(() =>
	original.value && draft.value ? customerChanges(original.value, draft.value) : {},
)
const dirty = computed(() => Object.keys(changes.value).length > 0)
const fieldErrors = computed(() => errorsByField(save.value.state.errors))
const errorList = computed(() => save.value.state.errors.map((e) => e.message))

function rowErrors(table: string): Record<number, string> {
	const out: Record<number, string> = {}
	for (const [path, message] of Object.entries(fieldErrors.value)) {
		const [t, row] = path.split(".")
		if (t === table && row) out[Number(row)] = message
	}
	return out
}

function resetDraft(fresh: CustomerDetail, keepEdits: boolean) {
	const pending =
		keepEdits && original.value && draft.value ? customerChanges(original.value, draft.value) : {}
	const kept = draft.value
	original.value = fresh.editable ? customerDraft(fresh) : null
	draft.value = fresh.editable ? customerDraft(fresh) : null
	if (draft.value && kept) {
		for (const [field, value] of Object.entries(pending)) {
			if (field === "contacts") draft.value.contacts = kept.contacts
			else if (field === "shipping_addresses") draft.value.shipping_addresses = kept.shipping_addresses
			else (draft.value.fields as Record<string, unknown>)[field] = value
		}
	}
}

// One default address: ticking one clears the others.
function setDefault(index: number, _key: string, value: boolean) {
	draft.value?.shipping_addresses.forEach((a, i) => (a.is_default = i === index && value ? 1 : 0))
}

function startSave() {
	if (!customer.value || !dirty.value) return
	if (save.value.state.step === "idle") save.value.runPreview(changes.value, customer.value.modified)
}

async function confirmSave() {
	if (!customer.value) return
	await save.value.confirm(customer.value.modified)
	if (save.value.state.step === "done") {
		const name = draft.value?.fields.shipper_name || customer.value.shipper_name
		await fetchCustomer(false)
		save.value.reset()
		toast.success(__("Saved {0}", [String(name)]))
	}
}

async function loadLatest() {
	await fetchCustomer(true)
	save.value.reset()
}

const LABELS: Record<string, string> = {
	shipper_name: __("Customer Name"),
	customer_code: __("Customer Code"),
	phone: __("Phone"),
	email: __("Email"),
	billing_address_line_1: __("Billing Address"),
	billing_city: __("Billing City"),
	billing_state: __("Billing State"),
	billing_zip: __("Billing ZIP"),
	credit_limit: __("Credit Limit"),
	payment_terms: __("Payment Terms"),
	contact_name: __("Name"),
	role: __("Role"),
	label: __("Label"),
	address_line_1: __("Address"),
	city: __("City"),
	state: __("State"),
	zip: __("ZIP"),
	is_default: __("Default"),
}
const diffRows = computed<DiffRow[]>(() => {
	const list: PreviewChange[] = save.value.state.preview?.preview?.changes ?? []
	const show = (v: unknown) => (v === null || v === undefined || v === "" ? "—" : String(v))
	return list.map((c) => {
		const table = c.doctype === "Shipper Contact Detail" ? __("Contact") : __("Address")
		if (c.field === "added") return { label: __("{0} Added", [table]), from: "—", to: show(c.to) }
		if (c.field === "removed") return { label: __("{0} Removed", [table]), from: show(c.from), to: "—" }
		const label = LABELS[c.field] ?? c.field
		return {
			label: c.doctype === "Shipper" ? label : `${table} · ${label}`,
			from: c.field === "is_default" ? (c.from ? __("Yes") : __("No")) : show(c.from),
			to: c.field === "is_default" ? (c.to ? __("Yes") : __("No")) : show(c.to),
		}
	})
})

// --- leaving with unsaved changes, keyboard ------------------------------------------------------------------
function guard(to: RouteLocationNormalized) {
	if (!dirty.value) return true
	dialog.danger({
		title: __("Discard unsaved changes?"),
		message: __("Your changes to this customer haven’t been saved. If you leave now they are lost."),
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
onBeforeRouteUpdate((to, from) => (to.params.customerId === from.params.customerId ? true : guard(to)))

function onKey(event: KeyboardEvent) {
	if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
		event.preventDefault()
		if (dirty.value) startSave()
		return
	}
	if (event.key === "Escape" && railOpen.value && !document.querySelector('[role="menu"], [role="dialog"]'))
		railOpen.value = false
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

// The open tab follows the URL (/customers/<id>/credit); Details has no suffix.
watch(
	() => props.tab,
	(value) => (tab.value = tabFromUrl(value)),
)
watch(
	tab,
	(value) => {
		const wanted = value === "details" ? undefined : value
		if ((props.tab || undefined) !== wanted)
			router.replace({ name: "customer", params: { customerId: props.customerId, tab: wanted } })
	},
	{ immediate: true },
)
watch(
	() => props.customerId,
	(id) => {
		save.value = createCustomerSave(id)
		customer.value = null
		fetchCustomer(false)
	},
	{ immediate: true },
)
</script>
