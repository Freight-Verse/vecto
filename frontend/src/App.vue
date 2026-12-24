<template>
	<ErrorState v-if="error" :error="error" class="m-8" />
	<AppShell v-else-if="ready">
		<RouterView />
	</AppShell>
	<ToastProvider />
	<Dialogs />
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue"
import { Dialogs, ToastProvider } from "frappe-ui"
import AppShell from "@/layouts/AppShell.vue"
import ErrorState from "@/components/ErrorState.vue"
import { useLayout } from "@/stores/layout"
import { useSession } from "@/stores/session"
import { useLive } from "@/realtime"
import { useSpace } from "@/stores/space"
import { ApiError } from "@/api"
import { startBuildCheck } from "@/build"

const session = useSession()
const layout = useLayout()
const space = useSpace()
const ready = ref(false)
// Another admin (or this user in another tab) changed a Load Status: badges and Kanban read the new list.
useLive(
	() => void session.refreshStatuses(),
	() => (ready.value ? { doctypes: ["Load Status"] } : null),
)
const error = ref<ApiError | null>(null)

onMounted(async () => {
	try {
		await session.load()
		if (session.boot?.user === "Guest") {
			window.location.href = `/login?redirect-to=${encodeURIComponent(window.location.pathname)}`
			return
		}
		// The Space (sidebar and pages) loads alongside; its own error state shows in the page if it fails.
		// Brief 0039: a newer build deployed while this page is open offers a reload.
		startBuildCheck(session.boot?.build)
		await Promise.all([layout.load(), space.load(session.boot?.default_space || "vecto")])
		ready.value = true
	} catch (e) {
		error.value = e instanceof ApiError ? e : new ApiError([{ code: "LOAD_FAILED", message: String(e) }])
	}
})
</script>
