<template>
	<!-- Search Everything (brief 0026, canvas board 48). The only file that imports Frappe UI's command palette, which
	     is experimental (ADR-0004). It draws the dialog, the listbox and the keyboard; rows and answers are ours. -->
	<CommandPalette
		v-model:open="open"
		v-model:query="query"
		:filterable="false"
		:title="__('Search Everything')"
		class="vecto-search text-shell text-vecto-ink"
		data-part="vecto.shell.search"
		@select="choose"
	>
		<div ref="field" @keydown.capture="onKey">
			<CommandPaletteInput
				:placeholder="__('Search loads, carriers, customers, actions…')"
				:aria-label="__('Search Everything')"
				role="combobox"
				aria-autocomplete="list"
				aria-expanded="true"
				class="!py-0 !text-shell !text-vecto-ink placeholder:!text-vecto-ink-muted"
			>
				<template #prefix>
					<VIcon name="search" :size="15" :stroke-width="2" class="shrink-0 text-vecto-ink-muted" />
				</template>
			</CommandPaletteInput>
		</div>
		<!-- Holds its height while an answer is on its way, so the list doesn't jump at every key. -->
		<div
			ref="list"
			:style="{ minHeight: state === 'loading' ? `${held}px` : undefined }"
			@pointermove="moved = true"
		>
			<CommandPaletteList class="max-h-80" :class="entries.length && 'py-1.5'">
				<CommandPaletteItem
					v-for="entry in entries"
					:key="entry.key"
					:value="entry"
					:label="entry.label"
					:as="entry.to ? 'a' : 'div'"
					v-bind="entry.to ? { href: router.resolve(entry.to).href } : {}"
					class="!mx-1.5 h-8 !rounded-3 !px-2.5 !py-0 !text-shell !text-vecto-ink data-[state=active]:!bg-vecto-hover max-lg:h-10"
				>
					<template #prefix>
						<span class="w-20 shrink-0 text-meta text-vecto-ink-muted">{{ entry.kind }}</span>
					</template>
					<span class="font-medium">{{ entry.label }}</span>
					<span v-if="entry.detail" class="ml-2 text-meta text-vecto-ink-muted">{{
						entry.detail
					}}</span>
					<template v-if="entry.note" #suffix>
						<ToneBadge v-if="entry.tone" :label="entry.note" :tone="entry.tone" />
						<span v-else class="text-meta text-vecto-ink-muted">{{ entry.note }}</span>
					</template>
				</CommandPaletteItem>
			</CommandPaletteList>
		</div>
		<div
			class="flex h-9 shrink-0 items-center gap-2 border-t border-vecto-line px-4 text-meta text-vecto-ink-muted"
		>
			<span role="status" class="min-w-0 flex-1 truncate" :class="error && 'text-vecto-danger-ink'">
				{{ status }}
			</span>
			<Button v-if="error" size="sm" :label="__('Retry')" @click="retryFromButton" />
		</div>
	</CommandPalette>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue"
import { useRoute, useRouter } from "vue-router"
import { Button } from "frappe-ui"
import {
	CommandPalette,
	CommandPaletteInput,
	CommandPaletteItem,
	CommandPaletteList,
	type CommandPaletteSelectEvent,
	type CommandPaletteValue,
} from "frappe-ui/experimental"
import ToneBadge from "@/components/ToneBadge.vue"
import VIcon from "@/components/VIcon.vue"
import { wantsNewTab } from "@/links"
import { navItems } from "@/navigation"
import { MIN_QUERY, matching, recordEntries, useRecordSearch, type Entry } from "@/search"
import { useLayout } from "@/stores/layout"
import { useSession } from "@/stores/session"
import { useSpace } from "@/stores/space"
import { __ } from "@/translate"

const open = defineModel<boolean>("open", { required: true })
const emit = defineEmits<{ assistant: []; theme: []; shortcuts: [] }>()

const route = useRoute()
const router = useRouter()
const session = useSession()
const space = useSpace()
const layout = useLayout()

const query = ref("")
const { groups, state, error, retry } = useRecordSearch(query)

// Actions are navigation, not tools; each is offered only when the user can use it.
const actions = computed<Entry[]>(() => {
	const boot = session.boot
	const kind = __("Action")
	const create = (key: string, label: string, list: string, allowed: unknown): Entry[] =>
		allowed && space.page({ legacyPath: `/${list}` })
			? [
					{
						key,
						kind,
						label,
						// Keep the search of a list that is already open behind the dialog.
						to: { name: list, query: { ...(route.name === list ? route.query : {}), new: "1" } },
					},
				]
			: []
	return [
		...create("action:new-load", __("New Load"), "loads", boot?.can_create_load),
		...create("action:new-customer", __("New Customer"), "customers", boot?.can_create_customer),
		...create("action:new-carrier", __("New Carrier"), "carriers", boot?.can_create_carrier),
		...(layout.locked("chat.open")
			? []
			: [
					{
						key: "action:assistant",
						kind,
						label: __("Ask Vecto AI Assistant"),
						note: "⌘J",
						run: () => emit("assistant"),
					},
				]),
		{ key: "action:theme", kind, label: __("Switch Theme"), run: () => emit("theme") },
		{
			key: "action:shortcuts",
			kind,
			label: __("Keyboard Shortcuts"),
			note: "?",
			run: () => emit("shortcuts"),
		},
	]
})
const pages = computed<Entry[]>(() =>
	navItems(space.space).map((item) => ({
		key: `page:${item.id}`,
		kind: __("Page"),
		label: item.label,
		note: item.section && __(item.section),
		to: item.to,
	})),
)
const entries = computed(() => [
	...recordEntries(groups.value, query.value.trim()),
	...matching(actions.value, query.value),
	...matching(pages.value, query.value),
])

const status = computed(() => {
	const text = query.value.trim()
	if (state.value === "loading") return __("Searching…")
	if (state.value === "error")
		return `${__("Couldn't search records.")} ${error.value?.errors[0]?.message ?? ""}`
	if (text && !entries.value.length) return __("No matches for “{0}”.", [text])
	if (text.length < MIN_QUERY) return __("Type at least {0} characters to find records.", [MIN_QUERY])
	const count =
		groups.value.reduce((sum, g) => sum + g.total, 0) +
		matching([...actions.value, ...pages.value], text).length
	return count === 1 ? __("1 result") : __("{0} results", [count])
})

// --- keyboard -------------------------------------------------------------------------------------------------
const field = ref<HTMLElement | null>(null)
const list = ref<HTMLElement | null>(null)
const held = ref(0)
const moved = ref(false) // the user chose a row for this text, so the first one isn't forced on them
let waiting = false // Enter was pressed before the answer to this text arrived
let replaying = false

watch(
	query,
	() => {
		moved.value = false
		waiting = false
		if (state.value !== "loading" || !held.value) held.value = list.value?.offsetHeight ?? 0
	},
	{ flush: "sync" },
)

function onKey(event: KeyboardEvent) {
	if (replaying || event.isComposing) return
	if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
		moved.value = true
		waiting = false
	} else if (event.key === "Enter" && state.value === "loading" && !moved.value) {
		event.preventDefault()
		event.stopPropagation()
		waiting = true
	}
}

/** The palette's own keys, so its highlight and its choice stay in one place. */
function press(key: string) {
	replaying = true
	field.value
		?.querySelector("input")
		?.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }))
	replaying = false
}

// Records appear above the actions: the first one becomes active, and a waiting Enter opens it.
watch(state, async (now) => {
	if (now !== "ready" && now !== "error") return
	held.value = 0
	await nextTick()
	if (state.value !== now || !open.value) return
	if (!moved.value) press("Home")
	if (waiting && now === "ready") press("Enter")
	waiting = false
})

function retryFromButton() {
	retry()
	field.value?.querySelector("input")?.focus() // the button goes away
}

function choose(value: CommandPaletteValue, event: CommandPaletteSelectEvent) {
	const entry = value as Entry
	if (entry.to) {
		const click = event.detail.originalEvent
		if (wantsNewTab(click)) return // the browser opens the link
		click.preventDefault()
		router.push(entry.to)
	} else entry.run?.()
}

// Another way out of the page (Back) closes it too.
watch(
	() => route.path,
	() => (open.value = false),
)
</script>
