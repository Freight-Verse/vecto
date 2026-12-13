<template>
	<div class="mx-auto max-w-6xl">
		<div class="mb-4 flex flex-wrap items-center gap-3">
			<h1 class="mr-auto text-xl font-semibold">Loads</h1>
			<input
				id="loads-search"
				v-model="query"
				type="search"
				placeholder="Load number, PO, shipper, location, carrier"
				aria-label="Filter Loads"
				class="w-80 rounded-md border border-vecto-line bg-vecto-raised px-3 py-1.5 text-sm"
				@keydown.enter="reload"
			/>
			<select
				v-model="category"
				aria-label="Status category"
				class="rounded-md border border-vecto-line bg-vecto-raised px-2 py-1.5 text-sm"
				@change="reload"
			>
				<option value="">All Categories</option>
				<option v-for="c in STATUS_CATEGORIES" :key="c" :value="c">{{ c }}</option>
			</select>
		</div>

		<ErrorState v-if="error" :error="error" />
		<div v-else class="overflow-x-auto rounded-lg border border-vecto-line bg-vecto-raised">
			<table class="w-full text-left text-sm">
				<thead class="bg-vecto-surface text-vecto-ink-secondary">
					<tr>
						<th class="px-4 py-2 font-medium">Load</th>
						<th class="px-4 py-2 font-medium">Status</th>
						<th class="px-4 py-2 font-medium">Shipper</th>
						<th class="px-4 py-2 font-medium">Lane</th>
						<th class="px-4 py-2 font-medium">Pickup</th>
						<th class="px-4 py-2 font-medium">Carrier</th>
					</tr>
				</thead>
				<tbody>
					<tr
						v-for="load in items"
						:key="load.name"
						class="cursor-pointer border-t border-vecto-line hover:bg-vecto-surface"
						tabindex="0"
						@click="open(load)"
						@keydown.enter="open(load)"
					>
						<td class="px-4 py-2 font-mono">{{ load.load_number }}</td>
						<td class="px-4 py-2"><StatusBadge :status="load.status" /></td>
						<td class="px-4 py-2">{{ load.shipper_title }}</td>
						<td class="px-4 py-2 text-vecto-ink-secondary">
							{{ [load.origin_title, load.destination_title].filter(Boolean).join(" → ") }}
						</td>
						<td class="px-4 py-2">{{ load.pickup_date }}</td>
						<td class="px-4 py-2">{{ load.assigned_carrier_title || "—" }}</td>
					</tr>
					<tr v-if="loading">
						<td colspan="6" class="px-4 py-3">
							<div class="h-4 animate-pulse rounded bg-vecto-line" />
						</td>
					</tr>
				</tbody>
			</table>
			<EmptyState
				v-if="!loading && !items.length"
				title="No Loads Match"
				text="Try another search or category."
			/>
		</div>
		<div v-if="nextCursor" class="mt-3 flex justify-center">
			<Button label="Load More" :loading="loading" @click="fetchPage" />
		</div>
	</div>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from "vue"
import { useRoute, useRouter } from "vue-router"
import { Button } from "frappe-ui"
import EmptyState from "@/components/EmptyState.vue"
import ErrorState from "@/components/ErrorState.vue"
import StatusBadge from "@/components/StatusBadge.vue"
import { ApiError, get } from "@/api"
import { STATUS_CATEGORIES, type LoadItem, type SearchResult } from "@/types"

const route = useRoute()
const router = useRouter()
const query = ref(String(route.query.q || ""))
const category = ref(String(route.query.category || ""))
const items = ref<LoadItem[]>([])
const nextCursor = ref<string | null>(null)
const loading = ref(false)
const error = ref<ApiError | null>(null)

async function fetchPage() {
	loading.value = true
	error.value = null
	try {
		const page = await get<SearchResult>("vecto.api.load.search", {
			query: query.value,
			status_category: category.value,
			cursor: nextCursor.value,
			limit: 25,
		})
		items.value.push(...page.items)
		nextCursor.value = page.next_cursor
	} catch (e) {
		error.value = e as ApiError
	} finally {
		loading.value = false
	}
}

function reload() {
	router.replace({
		query: {
			...(query.value && { q: query.value }),
			...(category.value && { category: category.value }),
		},
	})
	items.value = []
	nextCursor.value = null
	fetchPage()
}

function open(load: LoadItem) {
	router.push({ name: "load", params: { loadRef: load.load_number || load.name } })
}

watch(
	() => route.query.q,
	(q) => {
		if (String(q || "") !== query.value) {
			query.value = String(q || "")
			reload()
		}
	},
)
onMounted(fetchPage)
</script>
