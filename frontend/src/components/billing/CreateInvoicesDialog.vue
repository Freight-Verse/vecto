<template>
	<!-- Create Invoices (brief 0040 part 1, boards 210b, 210a): what will be created and skipped, nothing changed yet;
	     a button naming the count; then what was created, what failed and what was skipped. -->
	<Dialog v-model:open="open" size="lg" bare>
		<div class="flex flex-col text-shell" data-part="vecto.billing.create_invoices">
			<div class="px-4.5 pb-1 pt-4">
				<Dialog.Title class="text-[15px] font-semibold tracking-[-0.01em]">{{ title }}</Dialog.Title>
				<p class="mt-1 text-vecto-ink-secondary">{{ subtitle }}</p>
			</div>
			<div class="flex max-h-[60vh] flex-col gap-3 overflow-auto px-4.5 py-3">
				<p v-if="flow.state.busy && !preview" class="text-vecto-ink-muted">
					{{ __("Checking the loads…") }}
				</p>
				<p v-if="problem" role="alert" class="text-vecto-danger-ink">{{ problem }}</p>
				<template v-if="flow.state.step === 'done' && result">
					<RunSection
						v-if="created.length"
						tone="success"
						:title="__('Created · {0}', [created.length])"
						:rows="created"
					/>
					<RunSection
						v-if="failed.length"
						tone="danger"
						:title="__('Couldn\'t Create · {0}', [failed.length])"
						:rows="failed"
					/>
					<RunSection
						v-if="skipped.length"
						tone="warning"
						:title="__('Skipped · {0}', [skipped.length])"
						:rows="skipped"
					/>
				</template>
				<template v-else-if="preview?.preview">
					<RunSection
						v-if="willCreate.length"
						tone="success"
						:title="__('Will Create · {0}', [willCreate.length])"
						:rows="willCreate"
					/>
					<RunSection
						v-if="skipped.length"
						tone="warning"
						:title="__('Will Skip · {0}', [skipped.length])"
						:rows="skipped"
					/>
				</template>
			</div>
			<div class="flex items-center justify-end gap-2 px-4.5 pb-4 pt-1">
				<template v-if="flow.state.step === 'done'">
					<Button variant="solid" @click="open = false">{{ __("Done") }}</Button>
				</template>
				<template v-else>
					<Button :label="__('Cancel')" @click="open = false" />
					<Button
						variant="solid"
						:disabled="!willCreate.length || !current"
						:loading="flow.state.busy && !!preview"
						@click="confirmRun"
					>
						{{
							willCreate.length === 1
								? __("Create 1 Invoice")
								: __("Create {0} Invoices", [willCreate.length])
						}}
					</Button>
				</template>
			</div>
		</div>
	</Dialog>
</template>

<script setup lang="ts">
import { computed, defineComponent, h, ref, watch } from "vue"
import { Button, Dialog } from "frappe-ui"
import { formatAmount } from "@/list/format"
import {
	createLine,
	skipLine,
	type CreateRow,
	type CreateRun,
	type ResultRow,
	type SkipRow,
} from "@/modules/billingQueue"
import { __ } from "@/translate"
import { createWriteFlow } from "@/writeFlow"

const props = defineProps<{ loads: string[] }>()
const emit = defineEmits<{ done: [created: number] }>()
const open = defineModel<boolean>("open", { default: false })

type Line = { key: string; number: string; text: string }
const TONE = {
	success: "text-vecto-success-ink",
	warning: "text-vecto-warning-ink",
	danger: "text-vecto-danger-ink",
}
// One titled list of loads: the load number in mono, then what happens to it.
const RunSection = defineComponent({
	props: {
		title: { type: String, required: true },
		tone: { type: String as () => keyof typeof TONE, required: true },
		rows: { type: Array as () => Line[], required: true },
	},
	setup: (p) => () =>
		h("section", [
			h("h3", { class: ["mb-1 font-semibold", TONE[p.tone]] }, p.title),
			h(
				"ul",
				p.rows.map((r) =>
					h("li", { key: r.key, class: "flex gap-4 border-b border-vecto-line py-1.5" }, [
						h("span", { class: "w-[4.5rem] shrink-0 font-mono text-meta" }, r.number),
						h("span", { class: "min-w-0 flex-1 text-vecto-ink-secondary" }, r.text),
					]),
				),
			),
		]),
})

const flow = createWriteFlow("vecto.api.billing.create_invoices")
// A preview still on its way when the dialog closes must not stand for the next selection: wait for it, then ask
// again, and keep Create disabled until the preview on screen is for the loads selected now.
let again = false
function previewNow() {
	if (!open.value) return
	if (flow.state.busy) {
		again = true
		return
	}
	flow.back()
	flow.state.preview = null
	flow.state.result = null
	void flow.runPreview({ loads: [...props.loads] })
}
watch(open, previewNow, { immediate: true })
watch(
	() => flow.state.busy,
	(busy) => {
		if (busy || !again) return
		again = false
		previewNow()
	},
)
// The loads the preview on screen was asked for; Confirm then sends only the ones it said it would create.
const previewedFor = ref<string[]>([])
watch(
	() => flow.state.preview,
	(p) => {
		if (p) previewedFor.value = [...((flow.state.args.loads as string[] | undefined) ?? [])]
	},
)
const current = computed(
	() =>
		previewedFor.value.length === props.loads.length &&
		previewedFor.value.every((l, i) => l === props.loads[i]),
)
// A load the preview skipped is never invoiced by this run, even if it became ready since.
// The amounts and submit mode it showed go too: a load that changed since is refused, not invoiced unseen.
function confirmRun() {
	const create = preview.value?.preview?.create ?? []
	flow.state.args = {
		loads: create.map((r) => r.load),
		expected: Object.fromEntries(
			create.map((r) => [
				r.load,
				{
					amount: r.amount,
					currency: r.currency,
					customer: r.customer,
					customer_title: r.customer_title,
					party: r.party,
					party_new: r.party_new,
					submit: r.submit,
				},
			]),
		),
	}
	void flow.confirm()
}

// "Nothing can be done" comes back as a failure that still carries the preview: its skip list says why.
const preview = computed(
	() =>
		(flow.state.preview ??
			(flow.state.step === "input" ? flow.state.error?.result : null) ??
			null) as unknown as CreateRun | null,
)
const result = computed(() => flow.state.result as unknown as CreateRun | null)
const willCreate = computed<Line[]>(() =>
	(preview.value?.preview?.create ?? []).map((r: CreateRow) => ({
		key: r.load,
		number: r.load_number,
		text: createLine(r),
	})),
)
// After the run, its own answer says what was skipped: a load invoiced by someone else since the preview is
// skipped then, not listed among the results.
const skipRows = computed<SkipRow[]>(() => {
	const rows = new Map((preview.value?.preview?.skip ?? []).map((r) => [r.load, r]))
	if (flow.state.step === "done") for (const r of result.value?.preview?.skip ?? []) rows.set(r.load, r)
	const failed =
		flow.state.step === "preview" ? (flow.state.error?.result as CreateRun | undefined) : undefined
	for (const r of failed?.preview?.skip ?? []) rows.set(r.load, r)
	return [...rows.values()]
})
const skipped = computed<Line[]>(() =>
	skipRows.value.map((r: SkipRow) => ({
		key: r.load,
		number: r.load_number,
		text: skipLine(r),
	})),
)
const byLoad = computed(
	() =>
		new Map(
			[...(preview.value?.preview?.create ?? []), ...(result.value?.preview?.create ?? [])].map((r) => [
				r.load,
				r,
			]),
		),
)
// "Acme Retail · $1,090 · SINV-0413 Draft" (board 210a): the preview's customer and amount, the new invoice.
const created = computed<Line[]>(() =>
	(result.value?.results ?? [])
		.filter((r: ResultRow) => r.ok)
		.map((r) => {
			const p = byLoad.value.get(r.load)
			const state = p?.submit ? __("Submitted") : __("Draft")
			const parts = [
				p?.customer_title,
				p ? formatAmount(p.amount, p.currency) : null,
				`${r.invoice} ${state}`,
			]
			return { key: r.load, number: r.load_number, text: parts.filter(Boolean).join(" · ") }
		}),
)
const failed = computed<Line[]>(() =>
	(result.value?.results ?? [])
		.filter((r: ResultRow) => !r.ok)
		.map((r) => ({
			key: r.load,
			number: r.load_number,
			text: r.errors[0]?.message ?? __("Not created"),
		})),
)

const submitting = computed(() => (preview.value?.preview?.create ?? []).some((r) => r.submit))
const title = computed(() => {
	if (flow.state.step === "done")
		return __("Create Invoices · {0} created, {1} skipped", [
			created.value.length,
			skipped.value.length + failed.value.length,
		])
	return __("Create Invoices · preview, nothing has changed yet")
})
const subtitle = computed(() => {
	if (flow.state.step === "done")
		return submitting.value
			? __(
					"Created invoices are submitted in ERPNext; nothing was sent to customers. Skipped loads stay in the queue.",
				)
			: __(
					"Created invoices are drafts in ERPNext; nothing was sent to customers. Skipped loads stay in the queue.",
				)
	return submitting.value
		? __(
				"Each invoice is submitted in ERPNext; nothing is sent to customers. Loads that can't be invoiced stay in the queue.",
			)
		: __(
				"Each invoice is created as a draft in ERPNext; nothing is sent to customers. Loads that can't be invoiced stay in the queue.",
			)
})
// An error other than "nothing here can be invoiced" (which the skip list explains).
const problem = computed(() => {
	const e = flow.state.error
	// A preview with nothing to do lists why in its skips; a Confirm that ends with nothing done says so too.
	if (
		e &&
		!(flow.state.step === "input" && e.result && e.errors.every((x) => x.code === "NOTHING_TO_INVOICE"))
	)
		return e.errors?.[0]?.message || e.message
	const errors = (flow.state.step === "done" ? result.value : preview.value)?.errors ?? []
	const other = errors.find((e) => e.code !== "NOTHING_TO_INVOICE")
	return other?.message ?? ""
})

watch(
	() => flow.state.step,
	(step) => {
		if (step === "done") emit("done", created.value.length)
	},
)
</script>
