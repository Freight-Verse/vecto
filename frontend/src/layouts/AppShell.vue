<template>
	<div class="relative flex h-screen bg-vecto-paper text-shell text-vecto-ink">
		<!-- Below 1024 px an opened sidebar lies over the content; clicking outside closes it. -->
		<button
			v-if="narrow && navOpen"
			type="button"
			class="fixed inset-0 z-20 cursor-default"
			:aria-label="__('Close Sidebar')"
			@click="navOpen = false"
		/>
		<AppSidebar
			:collapsed="collapsed"
			:overlay="narrow && navOpen"
			:theme="theme"
			:full-name="fullName"
			:roles="roles"
			:profile-open="openMenu === 'profile'"
			:workspace="session.boot?.company || session.boot?.site_name || 'Vecto'"
			:workspace-open="openMenu === 'workspace'"
			:notifications-open="openMenu === 'notifications'"
			:unread="notifications.unread"
			@search="openSearch"
			@navigate="closeNavOnNarrow"
			@toggle-profile="toggleMenu('profile')"
			@toggle-workspace="toggleMenu('workspace')"
			@toggle-notifications="toggleMenu('notifications')"
		>
			<template #workspace-menu>
				<WorkspaceMenu
					v-if="openMenu === 'workspace'"
					:company="session.boot?.company ?? null"
					:site-name="session.boot?.site_name || ''"
					:member-count="session.boot?.member_count ?? 0"
					@close="openMenu = null"
				/>
			</template>
		</AppSidebar>
		<ProfileMenu
			v-if="openMenu === 'profile'"
			:full-name="fullName"
			:subtitle="profileRole(roles)"
			:theme="theme"
			:left="menuLeft"
			@choose="onProfile"
			@close="openMenu = null"
		/>
		<NotificationsPanel v-if="openMenu === 'notifications'" :left="menuLeft" @open="openNotification" />
		<div v-if="openMenu" class="fixed inset-0 z-30" aria-hidden="true" @click="openMenu = null" />

		<div class="relative flex min-w-0 flex-1 flex-col">
			<AppHeader
				:crumbs="crumbs"
				:sidebar-collapsed="collapsed"
				:sidebar-locked="sidebarLocked"
				:assistant-open="chatVisible || onAiPage"
				:assistant-locked="assistantLocked"
				:locked-by="layout.lockedBy || __('Your')"
				@toggle-sidebar="toggleNav"
				@toggle-assistant="toggleChat"
			/>
			<UpdateBar />
			<div class="relative flex min-h-0 flex-1">
				<!-- region: workspace -->
				<main id="workspace" class="min-w-0 flex-1 overflow-auto">
					<slot />
				</main>
				<AssistantPanel
					v-if="chatVisible"
					:width="layout.chat.width"
					:full-screen="layout.chat.fullScreen"
					:overlay="overlayPanels"
					:locked="{
						open: layout.locked('chat.open') && !narrow,
						fullScreen: layout.locked('chat.fullScreen'),
						width: layout.locked('chat.width'),
					}"
					:locked-by="layout.lockedBy || __('Your')"
					@resize="layout.setPanelWidth"
					@close="toggleChat"
					@toggle-full-screen="layout.set('chat.fullScreen', !layout.chat.fullScreen)"
				/>
			</div>
		</div>
		<ShortcutsDialog v-model="shortcutsOpen" />
		<SearchPalette
			v-model:open="searchOpen"
			@assistant="chatVisible || toggleChat()"
			@theme="theme = toggleTheme()"
			@shortcuts="shortcutsOpen = true"
		/>
	</div>
</template>

<script setup lang="ts">
import { __ } from "@/translate"
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { useRoute, useRouter } from "vue-router"
import AppHeader, { type Crumb } from "@/components/shell/AppHeader.vue"
import AppSidebar from "@/components/shell/AppSidebar.vue"
import AssistantPanel from "@/components/shell/AssistantPanel.vue"
import UpdateBar from "@/components/shell/UpdateBar.vue"
import ProfileMenu, { type ProfileAction } from "@/components/shell/ProfileMenu.vue"
import NotificationsPanel from "@/components/shell/NotificationsPanel.vue"
import SearchPalette from "@/components/shell/SearchPalette.vue"
import ShortcutsDialog from "@/components/shell/ShortcutsDialog.vue"
import WorkspaceMenu from "@/components/shell/WorkspaceMenu.vue"
import { recordLink, type NotificationLog } from "@/notifications"
import { recordTitle } from "@/recordTitle"
import { peek, railed, secondaryNav } from "@/secondaryNav"
import { onEvent, startLive } from "@/realtime"
import { useNotifications } from "@/stores/notifications"
import { navFor, navItems, profileRole } from "@/navigation"
import { useSpace } from "@/stores/space"
import { useChat } from "@/stores/chat"
import { shortcutFor } from "@/shortcuts"
import { useLayout } from "@/stores/layout"
import { useSession } from "@/stores/session"
import { currentTheme, toggleTheme } from "@/theme"
import {
	NARROW_BELOW,
	OVERLAY_PANELS_BELOW,
	RAIL_WIDTH,
	SIDEBAR_WIDTH,
	navCollapsed,
	useBelow,
} from "@/viewport"

const layout = useLayout()
const session = useSession()
const space = useSpace()
const route = useRoute()
const router = useRouter()

const theme = ref<"light" | "dark">(currentTheme() === "dark" ? "dark" : "light")
const fullName = computed(() => session.boot?.full_name || session.boot?.user || "")
const roles = computed(() => (session.boot?.roles as string[] | undefined) ?? [])

const narrow = useBelow(NARROW_BELOW)
const overlayPanels = useBelow(OVERLAY_PANELS_BELOW)
const navOpen = ref(false) // opened on a narrow screen; not saved
const chatDismissed = ref(false) // closed on a narrow screen while a role lock keeps it open; not saved
// One menu or panel at a time: profile menu, workspace menu or notifications (boards 49–51).
const openMenu = ref<"profile" | "workspace" | "notifications" | null>(null)
const notifications = useNotifications()
const shortcutsOpen = ref(false)
const searchOpen = ref(false)

const collapsed = computed(() =>
	navCollapsed(railed(layout.nav.collapsed, secondaryNav.value, peek.value), narrow.value, navOpen.value),
)
const menuLeft = computed(() => (collapsed.value ? RAIL_WIDTH : SIDEBAR_WIDTH) + 6)
// A role lock governs the saved choice on wide screens; on narrow ones the sidebar and panel can always be
// opened and closed, so they never cover the content for good.
const sidebarLocked = computed(() => !narrow.value && layout.locked("nav.collapsed"))
const assistantLocked = computed(() => !narrow.value && layout.locked("chat.open"))
// A page holding the Vecto AI block is the chat itself: the panel stays hidden there, at its own URL or a Space URL
// (its saved open state is kept). Which page holds it is configuration.
const onAiPage = computed(() => {
	const slug = route.name === "space-page" ? route.params.pageSlug : undefined
	const page = space.page(typeof slug === "string" ? { slug } : { legacyPath: route.path })
	return !!page?.blocks.some((b) => b.component === "vecto.ai.page")
})
const chatVisible = computed(
	() => !onAiPage.value && layout.chat.open && !(narrow.value && chatDismissed.value),
)

const crumbs = computed<Crumb[]>(() => {
	const item = navFor(route.path, navItems(space.space))
	if (!item) return [{ label: __(String(route.meta.title || "Vecto")) }]
	const list: Crumb[] = item.section ? [{ label: __(item.section) }] : []
	const ref_ = route.params.loadRef
	const record = recordTitle.value?.path === route.path ? recordTitle.value.title : null
	if (ref_) list.push({ label: item.label, to: item.to }, { label: String(ref_) })
	else if (record) list.push({ label: item.label, to: item.to }, { label: record })
	else if (item.title) list.push({ label: item.label, to: item.to }, { label: item.title })
	else list.push({ label: item.label })
	return list
})

function toggleMenu(menu: "profile" | "workspace" | "notifications") {
	openMenu.value = openMenu.value === menu ? null : menu
	if (openMenu.value === "notifications") notifications.load()
}

async function openNotification(log: NotificationLog) {
	openMenu.value = null
	const link = recordLink(log)
	await notifications.markRead(log).catch(() => {})
	if (link && "spa" in link) router.push(link.spa)
	else if (link) window.location.href = link.desk
}

function refreshUnread() {
	if (session.boot?.user) notifications.refreshCount(session.boot.user)
}

// The bell follows Frappe's `notification` event, sent to the user a Notification Log is for, and polls when realtime
// is down (brief 0031); window focus still refreshes it too. An open list reads its notifications again as well.
const bell = startLive(
	() => {
		refreshUnread()
		if (openMenu.value === "notifications") notifications.load()
	},
	{ modes: ["poll"] },
)
const stopBell = onEvent("notification", () => bell.notify())

function toggleNav() {
	if (narrow.value) navOpen.value = !navOpen.value
	else if (secondaryNav.value && !layout.nav.collapsed)
		peek.value = !peek.value // not saved
	else layout.set("nav.collapsed", !layout.nav.collapsed)
}

function closeNavOnNarrow() {
	if (narrow.value) navOpen.value = false
}

// Try in Chat (Settings → Suggested Actions) opens the panel with the question in its box. A role layout that locks
// the panel closed sends it to the Vecto AI page instead, whose box takes it the same way.
const chat = useChat()
watch(
	() => chat.composerDraft,
	(text) => {
		if (text === null || chatVisible.value || onAiPage.value) return
		toggleChat()
		if (!chatVisible.value) void router.push("/ai")
	},
)

function toggleChat() {
	if (onAiPage.value) return // the page is the chat
	if (!layout.locked("chat.open")) {
		chatDismissed.value = false
		layout.set("chat.open", !chatVisible.value)
	} else if (narrow.value) {
		chatDismissed.value = !chatDismissed.value
	}
}

function openSearch() {
	closeNavOnNarrow()
	openMenu.value = null
	searchOpen.value = true
}

// ⌘K closes the palette it opened. It never opens over a dialog: an unsaved form there would be lost.
function searchKey() {
	if (searchOpen.value) searchOpen.value = false
	else if (openMenu.value || !dialogOpen()) openSearch()
}

function onProfile(action: ProfileAction) {
	if (action === "theme") theme.value = toggleTheme()
	else if (action === "reset-layout") layout.reset()
	else if (action === "shortcuts") shortcutsOpen.value = true
	else if (action === "logout") window.location.href = "/api/method/logout"
}

function dialogOpen() {
	return !!document.querySelector('[role="dialog"]')
}

function onKey(event: KeyboardEvent) {
	if (event.key === "Escape") {
		// Top overlay first: menus, then dialogs (Frappe UI closes its own), then panels.
		if (openMenu.value) openMenu.value = null
		else if (dialogOpen()) return
		else if (narrow.value && navOpen.value) navOpen.value = false
		else if (chatVisible.value && !assistantLocked.value) toggleChat()
		return
	}
	const action = shortcutFor(event)
	if (!action) return
	event.preventDefault()
	if (action === "search") searchKey()
	else if (action === "assistant") {
		searchOpen.value = false
		toggleChat()
	} else if (action === "help") shortcutsOpen.value = true
}
onMounted(() => {
	window.addEventListener("keydown", onKey)
	window.addEventListener("focus", refreshUnread)
	refreshUnread()
})
onBeforeUnmount(() => {
	window.removeEventListener("keydown", onKey)
	window.removeEventListener("focus", refreshUnread)
	bell.stop()
	stopBell()
})
</script>
