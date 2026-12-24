<template>
	<!-- Report Problem (brief 0039, boards 215, 215a): the technical details the report sends, read-only, and an
	     optional note. Sent to the site's TMS Admins (Error Log and a notification); never record data. -->
	<Dialog v-model:open="open" size="lg" bare>
		<div class="flex flex-col text-shell" data-part="block-state.report">
			<div class="px-4 pb-2 pt-3.5">
				<Dialog.Title class="text-[15px] font-semibold tracking-[-0.01em]">
					{{ __("Report Problem") }}
				</Dialog.Title>
				<p class="mt-0.5 text-vecto-ink-secondary">
					{{
						__(
							"Sends these details to your company's TMS Admins, who see it in Error Log. No record data is included (no loads, customers or rates), only the technical details below.",
						)
					}}
				</p>
			</div>
			<div class="flex flex-col gap-3 px-4 pb-3.5">
				<dl
					class="grid grid-cols-[9rem_minmax(0,1fr)] gap-x-3 gap-y-1 rounded-4 border border-vecto-line bg-vecto-surface px-3 py-2.5 font-mono text-label"
				>
					<template v-for="[label, value] in rows" :key="label">
						<dt class="text-vecto-ink-muted">{{ label }}</dt>
						<dd class="whitespace-pre-wrap break-words">{{ value }}</dd>
					</template>
				</dl>
				<label class="flex flex-col gap-1">
					<span class="text-meta text-vecto-ink-secondary">
						{{ __("What were you doing?") }}
						<span class="text-vecto-ink-muted">{{ __("(optional)") }}</span>
					</span>
					<Textarea
						v-model="note"
						:rows="3"
						:maxlength="1000"
						:placeholder="__('For example: opened Loads from Home, then filtered by Delivered')"
					/>
				</label>
				<p v-if="failure" role="alert" class="text-meta text-vecto-danger-ink">{{ failure }}</p>
			</div>
			<div
				class="flex items-center justify-end gap-2 border-t border-vecto-line bg-vecto-surface px-4 py-2.5"
			>
				<Button :label="__('Cancel')" @click="open = false" />
				<Button variant="solid" :loading="sending" @click="send">{{ __("Send Report") }}</Button>
			</div>
		</div>
	</Dialog>
</template>

<script setup lang="ts">
import { ref, watch } from "vue"
import { Button, Dialog, Textarea, toast } from "frappe-ui"
import { post, type ApiError } from "@/api"
import { __ } from "@/translate"

const props = defineProps<{ rows: [string, string][]; details: Record<string, string | number> }>()
const emit = defineEmits<{ sent: [reference: string] }>()
const open = defineModel<boolean>("open", { default: false })

const note = ref("")
const sending = ref(false)
const failure = ref("")
watch(open, (o) => {
	if (o) {
		note.value = ""
		failure.value = ""
	}
})

async function send() {
	if (sending.value) return
	sending.value = true
	failure.value = ""
	try {
		const { reference } = await post<{ reference: string }>("vecto.api.ui.report_problem", {
			details: props.details,
			note: note.value.trim() || undefined,
		})
		toast.success(__("Report sent · reference {0}. TMS Admins see it in Error Log.", [reference]))
		emit("sent", reference)
		open.value = false
	} catch (e) {
		const err = e as ApiError
		failure.value = err.errors?.[0]?.message || err.message || __("The report couldn't be sent.")
	} finally {
		sending.value = false
	}
}
</script>
