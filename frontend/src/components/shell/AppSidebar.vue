<template>
	<!-- region: nav. Every size, colour and radius matches canvas boards 01 and 02 (Main.dc.html, `.nav`). -->
	<aside
		id="nav"
		:aria-label="__('Sidebar')"
		:class="[
			collapsed ? 'w-rail' : 'w-sidebar',
			overlay ? 'fixed inset-y-0 left-0 z-30 shadow-overlay' : '',
		]"
		class="flex shrink-0 flex-col border-r border-vecto-line bg-vecto-surface px-2 pb-2 text-shell text-vecto-ink"
	>
		<!-- Top row (boards 01, 02, 49, 51): workspace button and notifications bell. -->
		<div
			:class="
				collapsed
					? 'flex flex-col items-center gap-1 pb-1 pt-2'
					: 'flex h-11 items-center justify-between gap-1'
			"
		>
			<div class="relative min-w-0">
				<Tooltip :text="__('Switch Workspace')" side="right">
					<button
						type="button"
						:aria-label="__('Vecto · {0} · Switch Workspace', [workspace])"
						aria-haspopup="menu"
						:aria-expanded="workspaceOpen"
						class="flex h-8 items-center gap-1.5 rounded-3 border border-transparent hover:bg-vecto-hover"
						:class="collapsed ? 'w-9 justify-center' : 'px-1.5'"
						@click="emit('toggle-workspace')"
					>
						<img v-if="collapsed" :src="mark" alt="" class="size-avatar" />
						<template v-else>
							<img :src="lockup" alt="" class="h-5 w-auto" />
							<VIcon
								name="chevronDown"
								:size="14"
								:stroke-width="2"
								class="text-vecto-ink-muted"
							/>
						</template>
					</button>
				</Tooltip>
				<slot name="workspace-menu" />
			</div>
			<IconButton
				:label="__('Notifications, {0} unread', [unread])"
				:tooltip="__('Notifications · {0} Unread', [unread])"
				:side="collapsed ? 'right' : 'bottom'"
				:pressed="notificationsOpen"
				aria-haspopup="dialog"
				:aria-expanded="notificationsOpen"
				@click="emit('toggle-notifications')"
			>
				<VIcon name="bell" />
				<span
					v-if="unread"
					class="absolute right-1.5 top-1.25 size-1.75 rounded-full bg-vecto-danger ring-2 ring-vecto-surface"
					aria-hidden="true"
				/>
			</IconButton>
		</div>

		<Tooltip :text="__('Search Everything (⌘K)')" side="right">
			<button
				type="button"
				aria-keyshortcuts="Meta+K"
				:aria-label="collapsed ? __('Search') : undefined"
				class="mt-1 flex h-row w-full items-center gap-2.5 whitespace-nowrap rounded-3 border border-vecto-line bg-vecto-raised px-2.25 text-left text-vecto-ink-muted hover:bg-vecto-hover hover:text-vecto-ink max-lg:min-h-10"
				@click="emit('search')"
			>
				<VIcon name="search" :size="15" :stroke-width="2" />
				<template v-if="!collapsed">
					<span class="flex-1">{{ __("Search") }}</span>
					<kbd
						class="rounded-1 border border-b-2 border-vecto-line bg-vecto-surface px-1.25 py-px font-mono text-2xs font-medium text-vecto-ink-muted"
					>
						⌘K
					</kbd>
				</template>
			</button>
		</Tooltip>

		<nav :aria-label="__('Main')" class="-ml-2 mt-2.5 flex min-h-0 flex-col gap-px overflow-y-auto pl-2">
			<template v-for="group in groups" :key="group.section ?? 'top'">
				<template v-if="group.section">
					<!-- The rail: the divider folds the group too (Anupam, 2026-12-22); folded, it shows a chevron. -->
					<Tooltip v-if="collapsed" :text="foldTip(group.section, group.items.length)" side="right">
						<button
							type="button"
							:aria-expanded="!isFolded(group.section)"
							:aria-label="foldTip(group.section, group.items.length)"
							class="my-0.5 flex h-4 w-full shrink-0 items-center gap-1 rounded-3 px-1.5 text-vecto-ink-muted hover:bg-vecto-hover hover:text-vecto-ink-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-vecto-signal"
							@click="layout.setFolded(group.section, !isFolded(group.section))"
						>
							<span class="h-px flex-1 bg-vecto-line" aria-hidden="true" />
							<template v-if="isFolded(group.section)">
								<VIcon name="chevronRight" :size="10" :stroke-width="2" />
								<span class="h-px flex-1 bg-vecto-line" aria-hidden="true" />
							</template>
						</button>
					</Tooltip>
					<!-- Board 196: the heading folds its group, and a folded group says how many items it hides. -->
					<Tooltip v-else :text="foldLabel(group.section)" side="right">
						<button
							type="button"
							:aria-expanded="!isFolded(group.section)"
							:aria-label="foldLabel(group.section)"
							class="mt-1.5 flex h-nav-head w-full shrink-0 items-center gap-1.5 rounded-3 px-2.25 text-left text-label font-medium text-vecto-ink-muted hover:bg-vecto-hover hover:text-vecto-ink-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-vecto-signal max-lg:min-h-10"
							@click="layout.setFolded(group.section, !isFolded(group.section))"
						>
							<span class="flex-1">{{ __(group.section) }}</span>
							<span v-if="isFolded(group.section)" class="tabular-nums">{{
								group.items.length
							}}</span>
							<VIcon
								name="chevronDown"
								:size="12"
								:stroke-width="2"
								class="transition-transform duration-100 motion-reduce:transition-none"
								:class="isFolded(group.section) ? '-rotate-90' : ''"
							/>
						</button>
					</Tooltip>
				</template>
				<Tooltip
					v-for="item in shownItems(group, layout.nav.folded, activeId)"
					:key="item.to"
					:text="countedLabel(item.label, item.count ? counts[item.count] : undefined)"
					side="right"
					:disabled="!collapsed"
				>
					<RouterLink
						:to="item.to"
						:aria-label="collapsed ? item.label : undefined"
						:aria-current="isActive(item) ? 'page' : undefined"
						class="relative flex h-row w-full items-center gap-2.5 whitespace-nowrap rounded-3 px-2.25 text-vecto-ink max-lg:min-h-10"
						:class="isActive(item) ? 'bg-vecto-raised shadow-inset-line' : 'hover:bg-vecto-hover'"
						@click="emit('navigate')"
					>
						<span
							v-if="isActive(item)"
							class="absolute -left-2 bottom-1.75 top-1.75 w-0.75 rounded-marker bg-vecto-signal"
							aria-hidden="true"
						/>
						<VIcon :name="item.icon" :stroke-width="1.8" />
						<span v-if="!collapsed">{{
							countedLabel(item.label, item.count ? counts[item.count] : undefined)
						}}</span>
					</RouterLink>
				</Tooltip>
			</template>
		</nav>

		<div class="flex-grow" />
		<div class="border-t border-vecto-line pt-1.5">
			<ConnectionStatus :collapsed="collapsed" />
			<Tooltip :text="__('Profile and Settings')" side="right">
				<button
					type="button"
					aria-haspopup="menu"
					:aria-expanded="profileOpen"
					:aria-label="`${fullName}${role ? ', ' + role : ''}, profile menu`"
					class="flex h-profile w-full items-center gap-2.5 whitespace-nowrap rounded-3 px-2.25 text-left hover:bg-vecto-hover"
					@click="emit('toggle-profile')"
				>
					<span
						class="-ml-0.75 flex size-avatar shrink-0 items-center justify-center rounded-full bg-vecto-primary text-2xs font-semibold text-vecto-on-primary"
					>
						{{ initials(fullName) }}
					</span>
					<template v-if="!collapsed">
						<span class="flex min-w-0 flex-1 flex-col leading-stack">
							<span class="truncate">{{ fullName }}</span>
							<span v-if="role" class="truncate text-label text-vecto-ink-muted">{{
								role
							}}</span>
						</span>
						<VIcon
							name="chevronUpDown"
							:size="14"
							:stroke-width="2"
							class="text-vecto-ink-muted"
						/>
					</template>
				</button>
			</Tooltip>
		</div>
	</aside>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { useRoute } from "vue-router"
import { Tooltip } from "frappe-ui"
import IconButton from "@/components/IconButton.vue"
import ConnectionStatus from "@/components/shell/ConnectionStatus.vue"
import VIcon from "@/components/VIcon.vue"
import { initials, navFor, navGroups, navItems, profileRole, shownItems, type NavItem } from "@/navigation"
import { useLayout } from "@/stores/layout"
import { __ } from "@/translate"
import { useSpace } from "@/stores/space"
import { NAV_COUNTS, countedLabel } from "@/navCounts"
import { useLive } from "@/realtime"
import lockupLight from "../../../../docs/brand/vecto/vecto-lockup-light.svg"
import lockupDark from "../../../../docs/brand/vecto/vecto-lockup-dark.svg"
import markLight from "../../../../docs/brand/vecto/vecto-mark-light.svg"
import markDark from "../../../../docs/brand/vecto/vecto-mark-dark.svg"

const props = defineProps<{
	collapsed: boolean
	overlay: boolean
	theme: "light" | "dark"
	fullName: string
	roles: string[]
	profileOpen: boolean
	workspace: string
	workspaceOpen: boolean
	notificationsOpen: boolean
	unread: number
}>()
const emit = defineEmits<{
	search: []
	navigate: []
	"toggle-profile": []
	"toggle-workspace": []
	"toggle-notifications": []
}>()

const route = useRoute()
const space = useSpace()
const items = computed(() => navItems(space.space))
const groups = computed(() => navGroups(items.value))
const role = computed(() => profileRole(props.roles))

// Counts next to some labels (Intake · 3), read when the item is shown and again when what they count changes.
const counts = ref<Record<string, number>>({})
const counted = computed(() => [
	...new Set(items.value.flatMap((i) => (i.count && NAV_COUNTS[i.count] ? [i.count] : []))),
])
function loadCounts() {
	for (const key of counted.value)
		NAV_COUNTS[key]
			.load()
			.then((n) => (counts.value = { ...counts.value, [key]: n }))
			.catch(
				() =>
					(counts.value = Object.fromEntries(
						Object.entries(counts.value).filter(([k]) => k !== key),
					)),
			)
}
watch(counted, loadCounts, { immediate: true })
useLive(loadCounts, () =>
	counted.value.length ? { doctypes: counted.value.flatMap((k) => NAV_COUNTS[k].doctypes) } : null,
)
const lockup = computed(() => (props.theme === "dark" ? lockupDark : lockupLight))
const mark = computed(() => (props.theme === "dark" ? markDark : markLight))

const layout = useLayout()
const activeId = computed(() => navFor(route.path, items.value)?.id)

function isActive(item: NavItem) {
	return activeId.value === item.id
}
const isFolded = (section: string) => layout.nav.folded.includes(section)
const foldLabel = (section: string) =>
	isFolded(section) ? __("Show {0}", [__(section)]) : __("Hide {0}", [__(section)])
// The rail has no heading text: the tooltip names the group, and a folded one says how many items it holds.
const foldTip = (section: string, count: number) =>
	isFolded(section) ? __("Show {0} · {1}", [__(section), count]) : __("Hide {0}", [__(section)])
</script>
