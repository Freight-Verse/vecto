<template>
	<!-- region: nav (canvas boards 01, 02). Sizes follow frappe.io: 220 px, 30 px rows 4 px apart, 8 px radius. -->
	<aside
		id="nav"
		aria-label="Sidebar"
		:class="[
			collapsed ? 'w-rail' : 'w-sidebar',
			overlay ? 'fixed inset-y-0 left-0 z-30 shadow-overlay' : '',
		]"
		class="flex shrink-0 flex-col border-r border-vecto-line bg-vecto-surface px-2 pb-2 transition-[width]"
	>
		<div :class="collapsed ? 'flex flex-col items-center gap-1 pb-1 pt-2' : 'flex h-10 items-center'">
			<RouterLink
				to="/"
				aria-label="Vecto Home"
				class="flex h-8 items-center rounded-lg hover:bg-vecto-hover"
				:class="collapsed ? 'w-9 justify-center' : 'px-1.5'"
				@click="emit('navigate')"
			>
				<img v-if="collapsed" :src="mark" alt="" class="size-avatar" />
				<img v-else :src="lockup" alt="" class="h-5 w-auto" />
			</RouterLink>
		</div>

		<Tooltip text="Search Everything (⌘K)" side="right">
			<button
				type="button"
				aria-keyshortcuts="Meta+K"
				:aria-label="collapsed ? 'Search' : undefined"
				class="mt-1.5 flex h-row w-full items-center gap-2 rounded-lg border border-vecto-line bg-vecto-raised px-2 text-vecto-ink-muted hover:border-vecto-line-strong max-lg:min-h-10"
				:class="collapsed ? 'justify-center px-0' : ''"
				@click="emit('search')"
			>
				<VIcon name="search" :size="18" :stroke-width="1.5" />
				<template v-if="!collapsed">
					<span class="flex-1 text-left">Search</span>
					<kbd
						class="rounded border border-b-2 border-vecto-line bg-vecto-surface px-1 font-mono text-xs"
					>
						⌘K
					</kbd>
				</template>
			</button>
		</Tooltip>

		<nav aria-label="Main" class="-ml-2 mt-2 flex min-h-0 flex-col gap-1 overflow-y-auto pl-2">
			<template v-for="group in groups" :key="group.section ?? 'top'">
				<template v-if="group.section">
					<div v-if="collapsed" class="mx-1.5 my-2 h-px bg-vecto-line" role="separator" />
					<div v-else class="px-2 pb-0.5 pt-2 text-xs text-vecto-ink-muted">
						{{ group.section }}
					</div>
				</template>
				<Tooltip
					v-for="item in group.items"
					:key="item.to"
					:text="item.label"
					side="right"
					:disabled="!collapsed"
				>
					<RouterLink
						:to="item.to"
						:aria-label="collapsed ? item.label : undefined"
						:aria-current="isActive(item) ? 'page' : undefined"
						class="relative flex h-row w-full items-center gap-2 whitespace-nowrap rounded-lg px-2 max-lg:min-h-10"
						:class="[
							isActive(item)
								? 'bg-vecto-raised text-vecto-ink ring-1 ring-inset ring-vecto-line'
								: 'text-vecto-ink-secondary hover:bg-vecto-hover hover:text-vecto-ink',
							collapsed ? 'justify-center px-0' : '',
						]"
						@click="emit('navigate')"
					>
						<span
							v-if="isActive(item)"
							class="absolute -left-2 bottom-marker-inset top-marker-inset w-marker rounded-sm bg-vecto-signal"
							aria-hidden="true"
						/>
						<VIcon :name="item.icon" :size="18" :stroke-width="1.5" />
						<span v-if="!collapsed">{{ item.label }}</span>
					</RouterLink>
				</Tooltip>
			</template>
		</nav>

		<div class="flex-grow" />
		<div class="border-t border-vecto-line pt-1.5">
			<Tooltip text="Profile and Settings" side="right">
				<button
					ref="profileButton"
					type="button"
					aria-haspopup="menu"
					:aria-expanded="profileOpen"
					:aria-label="`${fullName}${role ? ', ' + role : ''}, profile menu`"
					class="flex h-profile w-full items-center gap-2 rounded-lg px-2 text-left hover:bg-vecto-hover"
					:class="collapsed ? 'justify-center px-0' : ''"
					@click="emit('toggle-profile')"
				>
					<span
						class="-ml-0.5 flex size-avatar shrink-0 items-center justify-center rounded-full bg-vecto-primary text-2xs font-semibold text-vecto-on-primary"
					>
						{{ initials(fullName) }}
					</span>
					<span v-if="!collapsed" class="flex min-w-0 flex-1 flex-col leading-4">
						<span class="truncate text-vecto-ink">{{ fullName }}</span>
						<span v-if="role" class="truncate text-xs text-vecto-ink-muted">{{ role }}</span>
					</span>
				</button>
			</Tooltip>
		</div>
	</aside>
</template>

<script setup lang="ts">
import { computed } from "vue"
import { useRoute } from "vue-router"
import { Tooltip } from "frappe-ui"
import VIcon from "@/components/VIcon.vue"
import { initials, navFor, navGroups, profileRole, type NavItem } from "@/navigation"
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
}>()
const emit = defineEmits<{ search: []; navigate: []; "toggle-profile": [] }>()

const route = useRoute()
const groups = computed(() => navGroups(props.roles))
const role = computed(() => profileRole(props.roles))
const lockup = computed(() => (props.theme === "dark" ? lockupDark : lockupLight))
const mark = computed(() => (props.theme === "dark" ? markDark : markLight))

function isActive(item: NavItem) {
	return navFor(route.path)?.to === item.to
}
</script>
