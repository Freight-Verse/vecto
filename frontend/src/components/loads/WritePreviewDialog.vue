<template>
	<!-- A write with a preview (ADR-0003, the board 36 pattern): optional inputs, then "Preview · nothing has changed
	     yet" with Field / Now / After Confirm, then Confirm once. Used by Tender and Dispatch (brief 0017). -->
	<Dialog v-model:open="open" size="xl" bare>
		<div class="flex max-h-[calc(100vh-48px)] flex-col text-shell">
			<div class="flex items-start gap-2.5 border-b border-vecto-line px-4 pb-3 pt-3.5">
				<div class="min-w-0 flex-1">
					<Dialog.Title class="text-[15px] font-semibold tracking-[-0.01em]">
						{{ title }}
					</Dialog.Title>
					<div v-if="subtitle" class="mt-0.5 text-meta text-vecto-ink-muted">{{ subtitle }}</div>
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
				<!-- Above the inputs and the preview: e.g. the compliance gate's answer (ComplianceNotice). -->
				<slot
					name="notice"
					:error="flow.state.error"
					:result="flow.state.preview"
					:step="flow.state.step"
				/>
				<template v-if="flow.state.step === 'input'">
					<slot :error="flow.state.error" />
				</template>
				<template v-else>
					<div class="flex items-center gap-1.5 text-meta font-medium text-vecto-ink-secondary">
						<span class="size-1.5 rounded-full bg-vecto-warning" aria-hidden="true" />
						{{ __("Preview · nothing has changed yet") }}
					</div>
					<!-- A write with nothing to compare (Run Now) shows only its preview slot. -->
					<div v-if="rows.length" class="overflow-clip rounded-4 border border-vecto-line">
						<table class="w-full table-fixed border-collapse">
							<thead>
								<tr>
									<th scope="col" :class="[TH, 'w-[34%]']">{{ __("Field") }}</th>
									<th scope="col" :class="[TH, 'w-[33%]']">{{ __("Now") }}</th>
									<th scope="col" :class="[TH, 'w-[33%]']">{{ __("After Confirm") }}</th>
								</tr>
							</thead>
							<tbody>
								<tr v-for="(row, i) in rows" :key="i">
									<td :class="TD" class="text-vecto-ink-secondary">{{ row.label }}</td>
									<td :class="TD" class="text-vecto-ink-muted line-through">
										{{ row.from }}
									</td>
									<td :class="TD" class="font-medium">{{ row.to }}</td>
								</tr>
							</tbody>
						</table>
					</div>
					<!-- Extra detail from the dry run, e.g. an invoice's lines. -->
					<slot name="preview" :result="flow.state.preview" />
					<div class="text-label text-vecto-ink-muted">
						{{
							__(
								"Confirm sends the same request again with one key, so a double click acts only once.",
							)
						}}
					</div>
				</template>
				<ErrorState v-if="flow.state.error && !handled(flow.state.error)" :error="flow.state.error" />
			</div>

			<div class="flex items-center gap-2 border-t border-vecto-line bg-vecto-surface px-4 py-2.5">
				<Button
					v-if="flow.state.step === 'preview' && hasInputs()"
					variant="ghost"
					:label="__('Back')"
					@click="flow.back()"
				/>
				<span class="flex-1" />
				<Button :label="__('Cancel')" @click="open = false" />
				<Button
					v-if="flow.state.step === 'input'"
					variant="solid"
					:label="__('Preview')"
					:disabled="disabled"
					:loading="flow.state.busy"
					@click="flow.runPreview(args)"
				/>
				<Button
					v-else
					variant="solid"
					:label="confirmLabel"
					:loading="flow.state.busy"
					@click="confirm"
				/>
			</div>
		</div>
	</Dialog>
</template>

<script setup lang="ts">
import { computed, ref, useSlots, watch } from "vue"
import { Button, Dialog } from "frappe-ui"
import ErrorState from "@/components/ErrorState.vue"
import type { ApiError } from "@/api"
import { createWriteFlow, type WriteResult, type PreviewChange } from "@/writeFlow"
import { __ } from "@/translate"

const props = defineProps<{
	method: string
	args: Record<string, unknown>
	title: string
	subtitle?: string
	confirmLabel: string
	disabled?: boolean
	// Values from the preview that Confirm sends back, so the server can refuse a different outcome (an amount).
	pin?: (preview: WriteResult) => Record<string, unknown>
	// How preview changes read: labels per field, and a formatter for values (titles, money).
	label: (field: string, change: PreviewChange) => string // the change too, to name the record
	// `side`: which column the value is for, for a preview that leaves a value out (a chat's title stays out of the
	// audit log, so the Vecto AI page shows it from what's on screen).
	show: (field: string, value: unknown, side?: "from" | "to") => string
	// Error codes the `notice` slot shows itself, so they aren't repeated in the error box.
	handles?: string[]
}>()
// confirming: the write was sent; settled: its outcome, with the error when it failed (an ApiError is a refusal, so
// nothing was written; any other error leaves the outcome unknown). previewed: the dry run's answer, with its
// refusal when the server already says no (an Ask for More sent earlier today).
const emit = defineEmits<{
	done: [result: WriteResult]
	confirming: []
	settled: [error: Error | null]
	previewed: [error: ApiError | null]
}>()
const open = defineModel<boolean>("open", { default: false })

const TH =
	"border-b border-vecto-line bg-vecto-surface px-2.5 py-1.75 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "border-b border-vecto-line px-2.5 py-1.75 [tr:last-child>&]:border-b-0"

const handled = (error: ApiError) =>
	!!props.handles?.length && (error.errors ?? []).every((e) => props.handles?.includes(e.code))

const slots = useSlots()
// Slots aren't reactive: check on each use, so a dialog reused for another write (Billing's two sides) sees its
// current inputs instead of the first ones.
const hasInputs = () => !!slots.default
const flow = ref(createWriteFlow(props.method))

// Each time it opens: a fresh flow; without inputs, go straight to the preview.
watch(
	open,
	(isOpen) => {
		if (!isOpen) return
		flow.value = createWriteFlow(props.method)
		if (!hasInputs()) void preview()
	},
	{ immediate: true },
)

const rows = computed(() =>
	(flow.value.state.preview?.preview?.changes ?? []).map((c) => ({
		label: props.label(c.field, c),
		from: props.show(c.field, c.from, "from"),
		to: props.show(c.field, c.to, "to"),
	})),
)

async function preview() {
	const shown = flow.value
	await shown.runPreview(props.args)
	if (shown === flow.value) emit("previewed", shown.state.error ?? null)
}

async function confirm() {
	emit("confirming")
	const shown = flow.value.state.preview
	if (props.pin && shown) flow.value.state.args = { ...flow.value.state.args, ...props.pin(shown) }
	await flow.value.confirm()
	const { step, error, uncertain } = flow.value.state
	// An unknown outcome is no refusal: it goes out as a plain Error, not an ApiError.
	emit("settled", step === "done" ? null : uncertain ? new Error(error?.message) : (error ?? null))
	if (flow.value.state.step === "done" && flow.value.state.result) {
		open.value = false
		emit("done", flow.value.state.result)
	}
}
</script>
