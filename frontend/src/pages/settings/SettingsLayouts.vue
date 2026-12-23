<template>
	<!-- Settings · Layouts and Locks (brief 0037, board 30): the layout every user (App) or a role starts from, and the
	     settings a role locks. A layout never grants or hides data. -->
	<SettingsFrame
		page="settings-layouts"
		part="vecto.settings.layouts"
		:title="__('Layouts and Locks')"
		:description="
			__(
				'Users start from their role\'s layout and can change it. Locked settings always use the role value. A layout never grants or hides data.',
			)
		"
	>
		<template #actions>
			<Button
				v-if="view?.can_edit"
				variant="solid"
				:label="__('Save Layout')"
				:disabled="!dirty"
				@click="saving = true"
			/>
		</template>

		<div
			class="flex flex-wrap items-end gap-3 rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
			data-part="vecto.settings.layouts.scope"
		>
			<div class="flex flex-col gap-1">
				<span class="text-meta text-vecto-ink-secondary">{{ __("Scope") }}</span>
				<TabButtons v-model="scope" :options="SCOPES" />
			</div>
			<div v-if="scope === 'Role'" class="flex min-w-56 flex-1 flex-col gap-1">
				<span class="text-meta text-vecto-ink-secondary">{{ __("Role") }}</span>
				<LinkValue
					:label="__('Role')"
					doctype="Role"
					title-field="role_name"
					:model-value="role"
					@update:model-value="(v: string | null) => (role = v || '')"
				/>
			</div>
			<div class="flex flex-col gap-1">
				<span class="text-meta text-vecto-ink-secondary">{{ __("Page") }}</span>
				<span class="flex h-7 items-center">{{ __("Shell (sidebar and Vecto AI)") }}</span>
			</div>
			<div v-if="scope === 'Role'" class="flex w-28 flex-col gap-1">
				<span class="text-meta text-vecto-ink-secondary">{{ __("Priority") }}</span>
				<TextInput
					v-model="priority"
					type="number"
					:aria-label="__('Priority')"
					:disabled="!view?.can_edit"
				/>
			</div>
		</div>

		<EmptyState
			v-if="scope === 'Role' && !role"
			:title="__('Pick a Role')"
			:description="__('Its layout and locks show here.')"
		/>
		<div
			v-else-if="loading && !view"
			class="h-32 animate-pulse rounded-4 bg-vecto-line"
			aria-busy="true"
		/>
		<ErrorState v-else-if="error" :error="error" @retry="load" />
		<div v-else-if="view" :class="TABLE_WRAP">
			<table class="w-full border-collapse" data-part="vecto.settings.layouts.table">
				<thead>
					<tr>
						<th scope="col" :class="TH">{{ __("Setting") }}</th>
						<th scope="col" :class="TH">{{ __("Path") }}</th>
						<th scope="col" :class="TH">{{ __("Value") }}</th>
						<th v-if="scope === 'Role'" scope="col" :class="TH">{{ __("Locked") }}</th>
					</tr>
				</thead>
				<tbody>
					<tr v-for="s in rows" :key="s.path" :class="ROW">
						<td :class="[TD, 'font-medium']">{{ s.label }}</td>
						<td :class="[TD, 'font-mono text-meta text-vecto-ink-secondary']">{{ s.path }}</td>
						<td :class="TD">
							<Switch v-model="s.value" :aria-label="s.label" :disabled="!view.can_edit" />
						</td>
						<td v-if="scope === 'Role'" :class="TD">
							<span class="flex items-center gap-1.5">
								<Switch
									v-model="s.locked"
									:aria-label="__('Lock {0}', [s.label])"
									:disabled="!view.can_edit"
								/>
								<VIcon v-if="s.locked" name="lock" class="size-3.5 text-vecto-ink-muted" />
							</span>
						</td>
					</tr>
				</tbody>
			</table>
			<p
				v-if="scope === 'Role' && view.own_layouts !== null"
				class="px-3.5 py-2.5 text-vecto-ink-secondary"
			>
				{{
					__(
						"{0} users with this role have their own layout. Locked settings replace their values on their next load.",
						[String(view.own_layouts)],
					)
				}}
			</p>
			<p v-else class="px-3.5 py-2.5 text-vecto-ink-secondary">
				{{ __("Everyone starts from this layout unless their role's layout sets the value.") }}
			</p>
		</div>

		<WritePreviewDialog
			v-if="view"
			v-model:open="saving"
			:method="SAVE_METHOD"
			:args="saveArgs"
			:title="scope === 'Role' ? __('Save the {0} Layout', [role]) : __('Save the App Layout')"
			:subtitle="__('Shell (sidebar and Vecto AI)')"
			:confirm-label="__('Save Layout')"
			:label="labelOf"
			:show="(_f: string, v: unknown) => shown(v)"
			@done="onSaved"
		>
			<template #preview="{ result }">
				<p v-for="t in notesOf(result)" :key="t" class="text-vecto-ink-secondary">{{ t }}</p>
			</template>
		</WritePreviewDialog>
	</SettingsFrame>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { Button, Switch, TabButtons, TextInput, toast } from "frappe-ui"
import EmptyState from "@/components/EmptyState.vue"
import ErrorState from "@/components/ErrorState.vue"
import VIcon from "@/components/VIcon.vue"
import LinkValue from "@/components/list/LinkValue.vue"
import SettingsFrame from "@/components/settings/SettingsFrame.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { get, type ApiError } from "@/api"
import { ROW, TABLE_WRAP, TD, TH, notesOf, shown } from "@/settings"
import { __ } from "@/translate"
import { viewMatches } from "./layouts"

type Setting = { path: string; label: string; value: boolean; locked: boolean }
type View = {
	page: string
	scope: "App" | "Role"
	role: string | null
	priority: number
	modified: string | null
	settings: Setting[]
	own_layouts: number | null
	can_edit: boolean
}

const PAGE = "shell"
const SAVE_METHOD = "vecto.api.role_layout.save"
const SCOPES = [
	{ value: "App", label: __("App") },
	{ value: "Role", label: __("Role") },
]

const scope = ref<"App" | "Role">("Role")
const role = ref("Dispatcher")
const priority = ref("0")
const view = ref<View | null>(null)
const rows = ref<Setting[]>([])
const loading = ref(false)
const error = ref<ApiError | null>(null)
const saving = ref(false)

const values = computed(() =>
	Object.fromEntries(
		rows.value
			.filter((r) => r.value !== view.value?.settings.find((s) => s.path === r.path)?.value)
			.map((r) => [r.path, r.value]),
	),
)
const locks = computed(() => rows.value.filter((r) => r.locked).map((r) => r.path))
const locksChanged = computed(
	() =>
		scope.value === "Role" &&
		rows.value.some((r) => r.locked !== view.value?.settings.find((s) => s.path === r.path)?.locked),
)
const priorityChanged = computed(
	() => scope.value === "Role" && Number(priority.value || 0) !== (view.value?.priority ?? 0),
)
// Edits count only against the view on screen for the picked scope and role (see viewMatches).
const current = computed(() => viewMatches(view.value, scope.value, role.value))
const dirty = computed(
	() =>
		current.value &&
		(Object.keys(values.value).length > 0 || locksChanged.value || priorityChanged.value),
)
const saveArgs = computed(() => ({
	page: PAGE,
	scope: scope.value,
	role: scope.value === "Role" ? role.value : undefined,
	values: values.value,
	locks: scope.value === "Role" ? locks.value : undefined,
	priority: scope.value === "Role" ? Number(priority.value || 0) : undefined,
	modified: view.value?.modified ?? undefined,
}))

function labelOf(field: string): string {
	const path = field.replace(/ locked$/, "")
	const label =
		rows.value.find((r) => r.path === path)?.label ?? (field === "priority" ? __("Priority") : path)
	return field.endsWith(" locked") ? __("{0} Locked", [label]) : label
}

// Only the latest request may fill the table: switching role mid-request leaves the older answer unused.
let ticket = 0
async function load() {
	if (scope.value === "Role" && !role.value) {
		view.value = null
		return
	}
	const mine = ++ticket
	loading.value = true
	try {
		const got = await get<View>("vecto.api.role_layout.get", {
			page: PAGE,
			scope: scope.value,
			role: scope.value === "Role" ? role.value : undefined,
		})
		if (mine !== ticket) return
		view.value = got
		rows.value = got.settings.map((s) => ({ ...s }))
		priority.value = String(got.priority)
		error.value = null
	} catch (e) {
		if (mine === ticket) error.value = e as ApiError
	} finally {
		if (mine === ticket) loading.value = false
	}
}

async function onSaved() {
	toast.success(__("Layout saved"))
	await load()
}

watch([scope, role], load, { immediate: true })
</script>
