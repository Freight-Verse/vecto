<template>
	<!-- One block of a page (ADR-0010, brief 0023): its component, or a state that says why not (brief 0039, boards
	     213–218). A failure stays inside the block; the rest of the page keeps working. On a page of cards (Home) the
	     state sits in a card that keeps the block's title. -->
	<section
		:data-part="`block.${block.instance}`"
		:data-component="block.component"
		class="flex min-h-0 min-w-0 flex-col"
		:aria-label="view_ ? blockName(block) : undefined"
	>
		<template v-if="view_">
			<div
				v-if="card"
				class="flex h-full min-h-48 flex-col overflow-clip rounded-4 border border-vecto-line bg-vecto-raised"
			>
				<div class="border-b border-vecto-line px-3.5 py-2.5 font-semibold text-shell">
					{{ blockName(block) }}
				</div>
				<BlockState v-bind="stateProps" size="card" class="flex-1" />
			</div>
			<BlockState v-else v-bind="stateProps" :details="rows" />
		</template>
		<component :is="view" v-else :key="attempt" v-bind="{ ...block.config, ...context }" />
		<ReportProblemDialog v-if="reporting" v-model:open="reporting" :rows="rows" :details="details" />
	</section>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, onErrorCaptured, onScopeDispose, ref, shallowRef, watch } from "vue"
import { toast } from "frappe-ui"
import BlockState, { type BlockAction } from "@/components/space/BlockState.vue"
import ReportProblemDialog from "@/components/space/ReportProblemDialog.vue"
import { buildState, markUpdated, reloadPage, showUpdateBar } from "@/build"
import { profileRole } from "@/navigation"
import { useBlockContext, useReportBroken } from "@/registry/context"
import { CORE_COMPONENTS } from "@/registry/core"
import { provideDenied, provideRefreshModes } from "@/registry/data"
import { ALL_MODES } from "@/realtime"
import { useSession } from "@/stores/session"
import { __ } from "@/translate"
import type { SpaceBlock } from "@/types"
import { unsavedSummary } from "@/unsaved"
import { blockName, blockState, detailRows, detailText, reportDetails, type Action } from "./blockStates"

const props = defineProps<{ block: SpaceBlock; card?: boolean; pageTitle?: string }>()

const session = useSession()
const failed = ref<string | null>(null)
const importFailed = ref(false)
const attempt = ref(0)
const failures = ref(0)
const reporting = ref(false)

// The record the block is bound to. Another record is a fresh start: an error or "No Access" was about the last one.
const context = useBlockContext(() => props.block)
const denied = ref(false)
provideDenied(() => (denied.value = true))
// What keeps the block current is what its component declares (brief 0031).
provideRefreshModes(props.block.refresh ?? ALL_MODES)
watch(
	() => context.value?.record?.name,
	() => {
		denied.value = false
		failed.value = null
		failures.value = 0
	},
)

// The component, loaded when shown. A failed import of its file means a newer build replaced it (board 213); any
// other failure lands in onErrorCaptured as a render error.
const view = shallowRef<ReturnType<typeof defineAsyncComponent> | null>(null)
watch(
	() => props.block.component,
	(id) => {
		const loader = CORE_COMPONENTS[id]
		importFailed.value = false
		view.value = loader
			? defineAsyncComponent(() =>
					loader().catch((error: unknown) => {
						importFailed.value = true
						throw error
					}),
				)
			: null
	},
	{ immediate: true },
)

const facts = computed(() => ({
	block: props.block,
	loaded: !!view.value,
	importFailed: importFailed.value,
	failed: failed.value,
	attempts: failures.value,
	denied: denied.value,
	hasRecord: !!context.value?.record,
	bar: showUpdateBar.value,
	roles: [profileRole(session.boot?.roles ?? [])].filter((r): r is string => !!r),
	allRoles: session.boot?.roles ?? [],
}))
const view_ = computed(() => blockState(facts.value))

useReportBroken(props.block.instance, () => !!view_.value)
watch(
	() => !!view_.value?.updated,
	(on) => markUpdated(props.block.instance, on),
	{ immediate: true },
)
onScopeDispose(() => markUpdated(props.block.instance, false))

const details = computed(() =>
	reportDetails({
		block: props.block,
		appVersion: session.boot?.vecto_version || "",
		build: buildState.own,
		page: props.pageTitle || blockName(props.block),
		path: window.location.pathname,
		error: failed.value,
		attempts: failures.value,
	}),
)
const rows = computed(() => detailRows(details.value))

const ACTIONS: Record<Action, () => Omit<BlockAction, "primary">> = {
	reload: () => ({ id: "reload", label: __("Reload Page"), run: reloadPage }),
	retry: () => ({ id: "retry", label: __("Try Again"), run: retry }),
	report: () => ({ id: "report", label: __("Report Problem"), run: () => (reporting.value = true) }),
	copy: () => ({ id: "copy", label: __("Copy Details"), icon: "copy", run: copy }),
}
const stateProps = computed(() => {
	const v = view_.value!
	return {
		state: v.state,
		tone: v.tone,
		icon: v.icon,
		title: v.title,
		text: v.text,
		alert: v.alert,
		actions: v.actions.map((a, i) => ({
			...ACTIONS[a](),
			primary: i === v.actions.length - 1 && a !== "copy",
		})),
		// Board 213a: a reload would discard what the page holds.
		note: v.state === "updated" ? unsavedNote() : null,
	}
})
function unsavedNote() {
	const summary = unsavedSummary()
	return summary ? __("Reload discards unsaved changes on this page: {0}.", [summary]) : null
}

onErrorCaptured((error) => {
	// One failure per attempt: a crash can be captured more than once (setup, then render).
	if (failed.value === null) failures.value += 1
	failed.value = error instanceof Error ? error.message : String(error)
	return false // handled here: the page and the other blocks keep working
})

function retry() {
	failed.value = null
	importFailed.value = false
	attempt.value += 1
}

async function copy() {
	try {
		await navigator.clipboard.writeText(detailText(rows.value))
		toast.success(__("Details copied"))
	} catch {
		toast.error(__("Couldn't copy. Open Technical Details and select the text."))
	}
}
</script>
