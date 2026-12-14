<template>
	<!-- Profile menu (canvas board 50): opens beside the sidebar's bottom edge. Built items only (brief 0010). -->
	<div
		ref="menu"
		role="menu"
		:aria-label="__('Profile')"
		class="fixed bottom-2 z-40 w-60 rounded-4 border border-vecto-line bg-vecto-overlay p-1 text-shell shadow-overlay"
		:style="{ left: `${left}px` }"
		@keydown="onKey"
	>
		<div class="mb-1 border-b border-vecto-line px-2 pb-2 pt-1.5">
			<div class="font-semibold">{{ fullName }}</div>
			<div v-if="subtitle" class="text-xs text-vecto-ink-muted">{{ subtitle }}</div>
		</div>
		<template v-for="item in items" :key="item.label">
			<div v-if="item.separator" class="my-1 h-px bg-vecto-line" role="separator" />
			<component
				:is="item.href ? 'a' : 'button'"
				:href="item.href"
				:type="item.href ? undefined : 'button'"
				role="menuitem"
				class="flex min-h-7 w-full items-center gap-2 whitespace-nowrap rounded-2 px-2 text-left hover:bg-vecto-hover focus:bg-vecto-hover focus:outline-none max-lg:min-h-10"
				@click="choose(item.action)"
			>
				<span class="flex-1">{{ item.label }}</span>
				<span v-if="item.hint" class="text-xs text-vecto-ink-muted">{{ item.hint }}</span>
			</component>
		</template>
	</div>
</template>

<script setup lang="ts">
import { __ } from "@/translate"
import { computed, nextTick, onMounted, ref } from "vue"

export type ProfileAction = "theme" | "reset-layout" | "shortcuts" | "desk" | "logout"

const props = defineProps<{
	fullName: string
	subtitle: string | null
	theme: "light" | "dark"
	left: number
}>()
const emit = defineEmits<{ choose: [action: ProfileAction]; close: [] }>()
const menu = ref<HTMLElement | null>(null)

const items = computed(() => [
	{ label: __("Theme"), hint: props.theme === "dark" ? __("Dark") : __("Light"), action: "theme" as const },
	{ label: __("Reset Layout to Role Default"), action: "reset-layout" as const },
	{ label: __("Keyboard Shortcuts"), hint: "?", action: "shortcuts" as const },
	{ label: __("Open Desk"), action: "desk" as const, href: "/app/vecto" }, // a link: ⌘-click opens a new tab
	{ label: __("Log Out"), action: "logout" as const, separator: true },
])

function buttons(): HTMLElement[] {
	return Array.from(menu.value?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? [])
}

function choose(action: ProfileAction) {
	emit("choose", action)
	if (action !== "theme") emit("close")
}

function onKey(event: KeyboardEvent) {
	const list = buttons()
	const at = list.indexOf(document.activeElement as HTMLElement)
	if (event.key === "ArrowDown" || event.key === "ArrowUp") {
		event.preventDefault()
		const step = event.key === "ArrowDown" ? 1 : -1
		list[(at + step + list.length) % list.length]?.focus()
	} else if (event.key === "Tab") {
		emit("close")
	}
}

onMounted(() => nextTick(() => buttons()[0]?.focus()))
</script>
