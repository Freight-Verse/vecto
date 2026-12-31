<template>
	<!-- Settings · AI Models, Personal Keys (brief 0050 part 2, board 125): whether people may add their own keys, the
	     roles that may, and what happens when a person's key fails. Turning keys on shows where chats will go first. -->
	<section
		class="flex flex-col gap-3 rounded-4 border border-vecto-line px-3.5 py-3"
		:aria-label="__('Personal Keys')"
		data-part="vecto.settings.ai_models.personal"
	>
		<div class="flex items-center gap-3">
			<h2 class="flex-1 font-semibold">{{ __("Personal Keys") }}</h2>
			<span class="text-meta text-vecto-ink-muted">{{
				personal.people === 1
					? __("1 person uses their own key")
					: __("{0} people use their own key", [personal.people])
			}}</span>
		</div>
		<label class="flex items-start gap-2.5">
			<Switch v-model="draft.on" />
			<span>
				<span class="font-medium">{{ __("Let People Add Their Own Keys") }}</span>
				<span :class="HELP" class="block">{{
					__("Their models show under My Models in the picker. Usage is billed to their key.")
				}}</span>
			</span>
		</label>
		<RoleChips
			:label="__('Roles That Can Add Keys')"
			:roles="roles"
			:model-value="draft.roles"
			:hint="__('None: TMS Admins only.')"
			@update:model-value="(v: string[]) => (draft.roles = v)"
		/>
		<label class="flex max-w-sm flex-col gap-1">
			<span class="text-meta text-vecto-ink-muted">{{ __("If Their Key Fails") }}</span>
			<Select v-model="draft.on_failure" :options="failureOptions" />
		</label>
		<div>
			<Button
				variant="solid"
				:label="__('Save Personal Keys')"
				:disabled="!Object.keys(changed).length"
				@click="saving = true"
			/>
		</div>
		<WritePreviewDialog
			v-if="saving"
			v-model:open="saving"
			method="vecto.api.ai_models.save_personal_keys"
			:args="{ values: changed, modified }"
			:title="__('Save Personal Keys')"
			:confirm-label="__('Save Personal Keys')"
			:label="(f: string) => LABELS[f] ?? f"
			:show="(_f: string, v: unknown) => shown(v)"
			@done="emit('saved')"
		>
			<template #preview="{ result }">
				<ul v-if="notesOf(result).length" class="list-disc pl-4 text-vecto-ink-secondary">
					<li v-for="(n, i) in notesOf(result)" :key="i">{{ n }}</li>
				</ul>
			</template>
		</WritePreviewDialog>
	</section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { Button, Select, Switch } from "frappe-ui"
import RoleChips from "@/components/settings/RoleChips.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { personalChanges, type PersonalKeys } from "@/modules/aiModels"
import { notesOf, shown } from "@/settings"
import { __ } from "@/translate"

const props = defineProps<{ personal: PersonalKeys; roles: string[]; modified: string }>()
const emit = defineEmits<{ saved: [] }>()

const HELP = "text-label text-vecto-ink-muted"
const LABELS: Record<string, string> = {
	personal_keys_on: __("Let People Add Their Own Keys"),
	personal_key_roles: __("Roles That Can Add Keys"),
	personal_on_failure: __("If Their Key Fails"),
}

const saving = ref(false)
// The values the edits are measured against: what was saved when the form last took the server's values.
const base = ref<PersonalKeys>(props.personal)
const draft = ref({
	on: props.personal.on,
	roles: [...props.personal.roles],
	on_failure: props.personal.on_failure,
})
const changed = computed(() => personalChanges(base.value, draft.value))
const failureOptions = computed(() =>
	props.personal.on_failure_options.map((o) => ({ label: __(o), value: o })),
)

// A live refresh takes what's saved now, but never replaces a change not yet saved.
watch(
	() => props.personal,
	(now) => {
		const keep = changed.value
		base.value = now
		draft.value = {
			on: "on" in keep ? draft.value.on : now.on,
			roles: "roles" in keep ? draft.value.roles : [...now.roles],
			on_failure: "on_failure" in keep ? draft.value.on_failure : now.on_failure,
		}
	},
)
</script>
