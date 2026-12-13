<template>
	<div class="relative flex h-screen bg-vecto-paper text-vecto-ink">
		<!-- Below 1024 px an opened sidebar lies over the content; tapping outside closes it. -->
		<button
			v-if="narrow && navOpen"
			class="fixed inset-0 z-20 cursor-default"
			aria-label="Close Navigation"
			@click="navOpen = false"
		/>

		<!-- region: nav -->
		<nav
			id="nav"
			:class="[
				collapsed ? 'w-14' : 'w-56',
				narrow && !collapsed ? 'fixed inset-y-0 left-0 z-30 shadow-xl' : '',
			]"
			class="flex shrink-0 flex-col border-r border-vecto-line bg-vecto-surface transition-all"
			aria-label="Main"
		>
			<RouterLink to="/" class="flex h-12 items-center gap-2 px-4" @click="closeNavOnNarrow">
				<span class="h-5 w-5 shrink-0 rounded-md bg-vecto-signal" aria-hidden="true" />
				<span v-if="!collapsed" class="font-semibold">Vecto</span>
			</RouterLink>
			<RouterLink
				v-for="item in navItems"
				:key="item.to"
				:to="item.to"
				:title="collapsed ? item.label : undefined"
				:aria-label="collapsed ? item.label : undefined"
				class="mx-2 flex items-center gap-2 rounded-md border-l-2 border-transparent px-2 py-1.5 text-sm text-vecto-ink-secondary hover:bg-vecto-raised max-lg:min-h-10"
				active-class="!border-vecto-signal bg-vecto-raised !text-vecto-ink"
				:exact-active-class="item.exact ? '!border-vecto-signal bg-vecto-raised !text-vecto-ink' : ''"
				@click="closeNavOnNarrow"
			>
				<span :class="item.icon" class="size-4 shrink-0" aria-hidden="true" />
				<span v-if="!collapsed">{{ item.label }}</span>
			</RouterLink>
			<div class="mt-auto p-2">
				<button
					class="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm text-vecto-ink-muted hover:bg-vecto-raised disabled:cursor-not-allowed disabled:opacity-60 max-lg:min-h-10"
					:aria-label="collapsed ? 'Expand Navigation' : 'Collapse Navigation'"
					:disabled="navLocked"
					:title="navLocked ? LOCKED_HINT : collapsed ? 'Expand Navigation' : undefined"
					@click="toggleNav"
				>
					<span
						:class="
							navLocked
								? 'lucide-lock'
								: collapsed
									? 'lucide-panel-left-open'
									: 'lucide-panel-left-close'
						"
						class="size-4 shrink-0"
						aria-hidden="true"
					/>
					<span v-if="!collapsed">Collapse</span>
				</button>
			</div>
		</nav>

		<div class="flex min-w-0 flex-1 flex-col">
			<header class="flex h-12 items-center gap-3 border-b border-vecto-line bg-vecto-surface px-4">
				<input
					ref="search"
					v-model="query"
					type="search"
					placeholder="Search Loads (⌘K)"
					aria-label="Search Loads"
					class="w-72 min-w-0 rounded-md border border-vecto-line bg-vecto-raised px-3 py-1 text-sm placeholder:text-vecto-ink-muted max-lg:min-h-10"
					@keydown.enter="runSearch"
				/>
				<div class="ml-auto flex items-center gap-2">
					<Button
						variant="ghost"
						:size="buttonSize"
						:label="theme === 'dark' ? 'Light' : 'Dark'"
						@click="theme = toggleTheme()"
					/>
					<Button
						variant="ghost"
						:size="buttonSize"
						:label="chatVisible ? 'Hide Assistant' : 'Assistant'"
						:disabled="chatLocked"
						:title="chatLocked ? LOCKED_HINT : undefined"
						@click="toggleChat"
					>
						<template #prefix>
							<span
								:class="chatLocked ? 'lucide-lock' : 'lucide-sparkles text-vecto-signal'"
								class="size-4"
								aria-hidden="true"
							/>
						</template>
					</Button>
					<Dropdown :options="userMenu">
						<Button
							variant="ghost"
							:size="buttonSize"
							:label="session.boot?.full_name || 'Account'"
						/>
					</Dropdown>
				</div>
			</header>

			<!-- region: workspace -->
			<main id="workspace" class="min-h-0 flex-1 overflow-auto p-6">
				<slot />
			</main>
		</div>

		<!-- region: chat -->
		<aside
			v-if="chatVisible"
			id="chat"
			:class="
				layout.chat.fullScreen
					? 'fixed inset-0 z-40'
					: narrow
						? 'fixed inset-y-0 right-0 z-30 w-96 max-w-full shadow-xl'
						: 'w-96'
			"
			class="flex shrink-0 flex-col border-l border-vecto-line bg-vecto-surface"
			aria-label="Vecto Assistant"
		>
			<div class="flex h-12 items-center gap-2 border-b border-vecto-line px-4">
				<span class="lucide-sparkles size-4 text-vecto-signal" aria-hidden="true" />
				<span class="text-sm font-medium">Vecto Assistant</span>
				<Button
					class="ml-auto"
					variant="ghost"
					:size="buttonSize"
					:label="layout.chat.fullScreen ? 'Exit Full Screen' : 'Full Screen'"
					:disabled="layout.locked('chat.fullScreen')"
					:title="layout.locked('chat.fullScreen') ? LOCKED_HINT : undefined"
					@click="layout.set('chat.fullScreen', !layout.chat.fullScreen)"
				>
					<template v-if="layout.locked('chat.fullScreen')" #prefix>
						<span class="lucide-lock size-4" aria-hidden="true" />
					</template>
				</Button>
				<Button
					v-if="!chatLocked"
					variant="ghost"
					:size="buttonSize"
					aria-label="Close Assistant"
					title="Close Assistant"
					@click="toggleChat"
				>
					<template #icon>
						<span class="lucide-x size-4" aria-hidden="true" />
					</template>
				</Button>
			</div>
			<EmptyState
				class="flex-1"
				title="Assistant Coming Soon"
				text="Chat arrives with the M1 chat epic. Agents can already use Vecto through MCP (docs/CONNECT_AI_CLIENT.md)."
			/>
		</aside>
	</div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue"
import { useRouter } from "vue-router"
import { Button, Dropdown } from "frappe-ui"
import EmptyState from "@/components/EmptyState.vue"
import { useLayout } from "@/stores/layout"
import { useSession } from "@/stores/session"
import { currentTheme, toggleTheme } from "@/theme"
import { navCollapsed, useNarrow } from "@/viewport"

const layout = useLayout()
const session = useSession()
const router = useRouter()
const theme = ref(currentTheme())
const query = ref("")
const search = ref<HTMLInputElement | null>(null)
const narrow = useNarrow()
const navOpen = ref(false) // opened on a narrow screen; not saved
const collapsed = computed(() => navCollapsed(layout.nav.collapsed, narrow.value, navOpen.value))
// A role lock governs the saved choice on wide screens; on narrow ones the sidebar can always be opened.
const navLocked = computed(() => !narrow.value && layout.locked("nav.collapsed"))
// Same rule for the assistant panel: on narrow screens it lies over the content, so it can always be closed there.
const chatDismissed = ref(false) // closed on a narrow screen while a role lock keeps it open; not saved
const chatVisible = computed(() => layout.chat.open && !(narrow.value && chatDismissed.value))
const chatLocked = computed(() => !narrow.value && layout.locked("chat.open"))
const buttonSize = computed(() => (narrow.value ? "lg" : "sm")) // 40 px touch targets below 1024 px

const navItems = [
	{ to: "/", label: "Home", icon: "lucide-house", exact: true },
	{ to: "/loads", label: "Loads", icon: "lucide-list", exact: false },
]
const LOCKED_HINT = "Set by your role's layout"
const userMenu = [
	{ label: "Reset Layout to Role Default", onClick: () => layout.reset() },
	{ label: "Open Desk", onClick: () => (window.location.href = "/app/vecto") },
	{ label: "Log Out", onClick: () => (window.location.href = "/api/method/logout") },
]

function toggleNav() {
	if (narrow.value) navOpen.value = !navOpen.value
	else layout.set("nav.collapsed", !layout.nav.collapsed)
}

function toggleChat() {
	if (!layout.locked("chat.open")) {
		chatDismissed.value = false
		layout.set("chat.open", !chatVisible.value)
	} else if (narrow.value) {
		chatDismissed.value = !chatDismissed.value
	}
}

function closeNavOnNarrow() {
	if (narrow.value) navOpen.value = false
}

function runSearch() {
	router.push({ path: "/loads", query: query.value ? { q: query.value } : {} })
}

function onKey(event: KeyboardEvent) {
	if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
		event.preventDefault()
		search.value?.focus()
	} else if (event.key === "Escape" && narrow.value) {
		if (navOpen.value) navOpen.value = false
		else if (chatVisible.value) toggleChat()
	}
}
onMounted(() => window.addEventListener("keydown", onKey))
onBeforeUnmount(() => window.removeEventListener("keydown", onKey))
</script>
