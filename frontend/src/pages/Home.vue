<template>
	<div class="mx-auto max-w-5xl p-6">
		<h1 class="mb-1 text-xl font-semibold">{{ __("Loads by Stage") }}</h1>
		<p class="mb-6 text-sm text-vecto-ink-muted">
			{{ __("Counts per status category. Select one to see its loads.") }}
		</p>
		<ErrorState v-if="error" :error="error" />
		<div v-else class="grid grid-cols-2 gap-3 md:grid-cols-5">
			<RouterLink
				v-for="category in STATUS_CATEGORIES"
				:key="category"
				:to="{ path: '/loads', query: { category } }"
				class="rounded-4 border border-vecto-line bg-vecto-raised p-4 hover:border-vecto-line-strong"
			>
				<p class="text-sm text-vecto-ink-secondary">{{ __(category) }}</p>
				<p class="mt-1 text-2xl font-semibold">
					<span
						v-if="counts[category] === undefined"
						class="inline-block h-7 w-8 animate-pulse rounded-1 bg-vecto-line"
					/>
					<template v-else>{{ counts[category] }}</template>
				</p>
			</RouterLink>
		</div>
	</div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue"
import ErrorState from "@/components/ErrorState.vue"
import { ApiError, get } from "@/api"
import { useSession } from "@/stores/session"
import { STATUS_CATEGORIES } from "@/types"

const session = useSession()
const counts = reactive<Record<string, number>>({})
const error = ref<ApiError | null>(null)

onMounted(async () => {
	try {
		await Promise.all(
			STATUS_CATEGORIES.map(async (category) => {
				const statuses = session.statusesIn(category)
				counts[category] = statuses.length
					? await get<number>("frappe.client.get_count", {
							doctype: "Load Order",
							filters: [["status", "in", statuses]],
						})
					: 0
			}),
		)
	} catch (e) {
		error.value = e as ApiError
	}
})
</script>
