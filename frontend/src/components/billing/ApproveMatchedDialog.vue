<template>
	<!-- Approve Matched (brief 0040 part 2b, boards 211c, 211a): which selected bills will be approved (every line
	     Matches or is Within Tolerance) and which skipped, nothing changed yet; a button naming the count; then what
	     was approved, what failed and what was skipped. -->
	<Dialog v-model:open="open" size="lg" bare>
		<div class="flex flex-col text-shell" data-part="vecto.billing.approve_matched">
			<div class="px-4.5 pb-1 pt-4">
				<Dialog.Title class="text-[15px] font-semibold tracking-[-0.01em]">{{ title }}</Dialog.Title>
				<p class="mt-1 text-vecto-ink-secondary">{{ subtitle }}</p>
			</div>
			<div class="flex max-h-[60vh] flex-col gap-3 overflow-auto px-4.5 py-3">
				<p v-if="flow.state.busy && !preview" class="text-vecto-ink-muted">
					{{ __("Checking the bills…") }}
				</p>
				<p v-if="problem" role="alert" class="text-vecto-danger-ink">{{ problem }}</p>
				<template v-if="flow.state.step === 'done' && result">
					<RunSection
						v-if="created.length"
						tone="success"
						:title="__('Approved · {0}', [created.length])"
						:rows="created"
					/>
					<RunSection
						v-if="failed.length"
						tone="danger"
						:title="__('Couldn\'t Approve · {0}', [failed.length])"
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
						v-if="failed.length"
						tone="danger"
						:title="__('Couldn\'t Approve · {0}', [failed.length])"
						:rows="failed"
					/>
					<RunSection
						v-if="willCreate.length"
						tone="success"
						:title="__('Will Approve · {0}', [willCreate.length])"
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
								? __("Approve 1 Bill")
								: __("Approve {0} Bills", [willCreate.length])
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
	approveLine,
	skipText,
	type MatchedApprove,
	type MatchedResult,
	type MatchedRun,
	type MatchedSkip,
} from "@/modules/freightBills"
import { __ } from "@/translate"
import { createWriteFlow } from "@/writeFlow"

const props = defineProps<{ bills: string[] }>()
const emit = defineEmits<{ done: [created: number] }>()
const open = defineModel<boolean>("open", { default: false })

type Line = { key: string; number: string; text: string }
const TONE = {
	success: "text-vecto-success-ink",
	warning: "text-vecto-warning-ink",
	danger: "text-vecto-danger-ink",
}
// One titled list of bills: the bill number in mono, then what happens to it.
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

const flow = createWriteFlow("vecto.api.freight_bill.approve_matched")
// A preview still on its way when the dialog closes must not stand for the next selection: wait for it, then ask
// again, and keep Approve disabled until the preview on screen is for the bills selected now.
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
	void flow.runPreview({ bills: [...props.bills] })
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
// The bills the preview on screen was asked for; Confirm then sends only the ones it said it would approve.
const previewedFor = ref<string[]>([])
watch(
	() => flow.state.preview,
	(p) => {
		if (p) previewedFor.value = [...((flow.state.args.bills as string[] | undefined) ?? [])]
	},
)
const current = computed(
	() =>
		previewedFor.value.length === props.bills.length &&
		previewedFor.value.every((l, i) => l === props.bills[i]),
)
// A bill the preview skipped is never approved by this run, even if it matches since.
function confirmRun() {
	const ready = preview.value?.preview?.approve ?? []
	// Each bill as it was previewed: one changed since is reported, not approved at amounts nobody saw.
	flow.state.args = {
		bills: ready.map((r) => r.bill),
		versions: Object.fromEntries(ready.map((r) => [r.bill, r.modified])),
		amounts: Object.fromEntries(ready.map((r) => [r.bill, r.amount])), // at the amounts shown, or not at all
	}
	void flow.confirm()
}

// "Nothing can be done" comes back as a failure that still carries the preview: its skip list says why.
const preview = computed(
	() =>
		(flow.state.preview ??
			(flow.state.step === "input" ? flow.state.error?.result : null) ??
			null) as unknown as MatchedRun | null,
)
const result = computed(() => flow.state.result as unknown as MatchedRun | null)
const willCreate = computed<Line[]>(() =>
	(preview.value?.preview?.approve ?? []).map((r: MatchedApprove) => ({
		key: r.bill,
		number: r.bill_number,
		text: approveLine(r),
	})),
)
// After the run, its own answer says what was skipped: a bill approved by someone else since the preview is skipped
// then, not listed among the results.
const skipRows = computed<MatchedSkip[]>(() => {
	const rows = new Map((preview.value?.preview?.skip ?? []).map((r) => [r.bill, r]))
	if (flow.state.step === "done") for (const r of result.value?.preview?.skip ?? []) rows.set(r.bill, r)
	const failed =
		flow.state.step === "preview" ? (flow.state.error?.result as MatchedRun | undefined) : undefined
	for (const r of failed?.preview?.skip ?? []) rows.set(r.bill, r)
	return [...rows.values()]
})
const skipped = computed<Line[]>(() =>
	skipRows.value.map((r: MatchedSkip) => ({ key: r.bill, number: r.bill_number, text: skipText(r) })),
)
const byBill = computed(
	() =>
		new Map(
			[...(preview.value?.preview?.approve ?? []), ...(result.value?.preview?.approve ?? [])].map(
				(r) => [r.bill, r],
			),
		),
)
// "Ridgeline Freight · $1,850.00 · PINV-0288" (board 211a): the preview's carrier and amount, the new invoice.
const created = computed<Line[]>(() =>
	(result.value?.results ?? [])
		.filter((r: MatchedResult) => r.ok)
		.map((r) => {
			const p = byBill.value.get(r.bill)
			const parts = [
				p?.carrier_title,
				p ? formatAmount(p.amount, p.currency) : null,
				r.purchase_invoice,
			]
			return { key: r.bill, number: r.bill_number, text: parts.filter(Boolean).join(" · ") }
		}),
)
// A Confirm where every bill failed comes back as a failure: its results still say why, bill by bill.
const failedRun = computed(() =>
	flow.state.step === "preview" ? (flow.state.error?.result as MatchedRun | undefined) : undefined,
)
const failed = computed<Line[]>(() =>
	((result.value ?? failedRun.value)?.results ?? [])
		.filter((r: MatchedResult) => !r.ok)
		.map((r) => ({
			key: r.bill,
			number: r.bill_number,
			text: r.errors[0]?.message ?? __("Not approved"),
		})),
)

const title = computed(() => {
	if (flow.state.step === "done")
		return __("Approve Matched · {0} approved, {1} skipped", [
			created.value.length,
			skipped.value.length + failed.value.length,
		])
	return __("Approve Matched · preview, nothing has changed yet")
})
const subtitle = computed(() =>
	flow.state.step === "done"
		? __(
				"Each approved bill has its carrier's Purchase Invoice in ERPNext; nothing is paid yet. Skipped bills stay to review.",
			)
		: __(
				"Only bills whose every line matches the load are approved, at the agreed amounts. The rest stay to review on their page.",
			),
)
// An error other than "nothing here can be approved" (which the skip list explains).
const problem = computed(() => {
	const e = flow.state.error
	// A preview with nothing to do lists why in its skips; a Confirm that ends with nothing done says so too.
	if (
		e &&
		!(flow.state.step === "input" && e.result && e.errors.every((x) => x.code === "NOTHING_TO_APPROVE"))
	) {
		if (!e.errors?.length && failed.value.length) return __("No bill was approved.")
		return e.errors?.[0]?.message || e.message
	}
	const errors = (flow.state.step === "done" ? result.value : preview.value)?.errors ?? []
	const other = errors.find((e) => e.code !== "NOTHING_TO_APPROVE")
	return other?.message ?? ""
})

watch(
	() => flow.state.step,
	(step) => {
		if (step === "done") emit("done", created.value.length)
	},
)
</script>
