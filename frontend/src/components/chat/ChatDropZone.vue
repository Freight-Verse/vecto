<template>
	<!-- Dropping files on the chat (board 131): shows while files are dragged over the chat, hands them to the box. -->
	<span ref="self" class="hidden" aria-hidden="true" />
	<div
		v-if="over"
		class="pointer-events-none absolute inset-3 z-20 flex flex-col items-center justify-center gap-1.5 rounded-4 border-2 border-dashed border-vecto-line-strong bg-vecto-raised px-6 text-center"
		role="status"
		data-part="vecto.chat.dropzone"
	>
		<VIcon name="fileUp" :size="22" :stroke-width="1.8" />
		<p class="font-semibold">{{ __("Drop Files to Attach") }}</p>
		<p class="max-w-sm text-meta text-vecto-ink-muted">
			{{
				__(
					"PDFs and images (PNG, JPG), up to {0} MB each. They upload now, only you can open them, and they go to the model when you send. Uploads you don't send are removed after a day.",
					[mb],
				)
			}}
		</p>
	</div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue"
import VIcon from "@/components/VIcon.vue"
import { hasFiles } from "@/chatFiles"
import { __ } from "@/translate"

// The zone covers its parent (a positioned element) and listens on it, so the chat's markup stays as it is.
const props = withDefaults(defineProps<{ enabled?: boolean; maxBytes?: number }>(), {
	enabled: true,
	maxBytes: 20 * 1024 * 1024,
})
const emit = defineEmits<{ files: [files: File[]] }>()
const over = ref(false)
const mb = computed(() => Math.round(props.maxBytes / (1024 * 1024)))
let depth = 0 // dragenter and dragleave fire for every child the pointer crosses
let host: HTMLElement | null = null
const self = ref<HTMLElement | null>(null)

function enter(e: DragEvent) {
	if (!props.enabled || !hasFiles(e.dataTransfer)) return
	e.preventDefault()
	depth++
	over.value = true
}
function overHost(e: DragEvent) {
	if (!props.enabled || !hasFiles(e.dataTransfer)) return
	e.preventDefault() // lets the drop happen here, not open the file in the tab
	if (e.dataTransfer) e.dataTransfer.dropEffect = "copy"
}
function leave(e: DragEvent) {
	if (!over.value || !hasFiles(e.dataTransfer)) return
	depth = Math.max(0, depth - 1)
	if (!depth) over.value = false
}
function drop(e: DragEvent) {
	if (!props.enabled || !hasFiles(e.dataTransfer)) return
	e.preventDefault()
	depth = 0
	over.value = false
	emit("files", Array.from(e.dataTransfer?.files ?? []))
}
function escape(e: KeyboardEvent) {
	if (e.key === "Escape" && over.value) {
		depth = 0
		over.value = false
	}
}

onMounted(() => {
	host = (self.value?.parentElement ?? null) as HTMLElement | null
	host?.addEventListener("dragenter", enter)
	host?.addEventListener("dragover", overHost)
	host?.addEventListener("dragleave", leave)
	host?.addEventListener("drop", drop)
	window.addEventListener("keydown", escape)
})
onBeforeUnmount(() => {
	host?.removeEventListener("dragenter", enter)
	host?.removeEventListener("dragover", overHost)
	host?.removeEventListener("dragleave", leave)
	host?.removeEventListener("drop", drop)
	window.removeEventListener("keydown", escape)
})
</script>
