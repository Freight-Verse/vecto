<template>
	<!-- Settings · AI Models (brief 0050 part 1, board 125): the model providers as cards, the models people can
	     choose (a row opens its form beside the list), and the chat defaults. Every change shows a preview first.
	     Keys are never shown again: a card shows only the last four characters. TMS Admins only. -->
	<SettingsFrame
		page="settings-ai-models"
		part="vecto.settings.ai_models"
		:title="__('AI Models')"
		:description="
			__(
				'Fetch Models reads each provider\'s current list, so new models need no code change. Keys are never shown again.',
			)
		"
	>
		<template #actions>
			<Dropdown :options="addOptions" align="end">
				<Button
					variant="solid"
					:label="__('Add Provider')"
					data-part="vecto.settings.ai_models.add"
				/>
			</Dropdown>
		</template>

		<div v-if="loading && !data" class="h-40 animate-pulse rounded-4 bg-vecto-line" aria-busy="true" />
		<ErrorState v-else-if="error && !data" :error="error" @retry="load" />
		<template v-else-if="data">
			<section :aria-label="__('Providers')" data-part="vecto.settings.ai_models.providers">
				<h2 class="pb-2 font-semibold">{{ __("Providers") }}</h2>
				<div class="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
					<div
						v-for="p in data.providers"
						:key="p.kind"
						class="flex flex-col gap-1.5 rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
						:data-kind="p.kind"
					>
						<div class="flex items-center gap-2">
							<span class="flex-1 font-semibold">{{ p.label }}</span>
							<ToneBadge v-bind="providerBadge(p.state)" />
						</div>
						<div class="text-meta text-vecto-ink-muted">
							{{ __("{0} · {1} active", [p.api, p.active_models]) }}
						</div>
						<div class="font-mono text-meta text-vecto-ink-secondary">
							{{
								p.kind === "openai_compatible" && p.base_url
									? p.base_url
									: __("Key {0}", [shownKey(p)])
							}}
						</div>
						<div class="flex flex-wrap gap-2 pt-1">
							<span v-if="p.state === 'elsewhere'" class="text-meta text-vecto-ink-muted">{{
								__("It has its own Base URL: manage it in Frappe's Settings → Models.")
							}}</span>
							<template v-else-if="p.state === 'not_set_up'">
								<Button :label="__('Set Up')" @click="connectKind = p.kind" />
							</template>
							<template v-else>
								<Button
									:label="__('Test Connection')"
									:loading="testingKind === p.kind"
									@click="testSaved(p)"
								/>
								<Button :label="__('Fetch Models')" @click="startWrite('fetch', p)" />
								<Button
									v-if="p.kind !== 'openai_compatible'"
									:label="p.key_set ? __('Replace Key') : __('Add Key')"
									@click="startWrite('key', p)"
								/>
								<Button v-else :label="__('Change URL')" @click="connectKind = p.kind" />
								<Button
									:label="p.state === 'off' ? __('Turn On') : __('Turn Off')"
									@click="startWrite('toggle', p)"
								/>
							</template>
						</div>
					</div>
				</div>
			</section>

			<section
				class="rounded-4 border border-vecto-line"
				:aria-label="__('Models People Can Choose')"
				data-part="vecto.settings.ai_models.models"
			>
				<div class="flex items-center gap-3 px-3.5 py-2.5">
					<h2 class="flex-1 font-semibold">{{ __("Models People Can Choose") }}</h2>
					<span class="text-meta text-vecto-ink-muted">{{
						__("Chat lists the active models each role allows, in this order.")
					}}</span>
				</div>
				<EmptyState
					v-if="!data.models.length"
					:title="__('No Models Yet')"
					:description="__('Connect a provider to choose its models.')"
				/>
				<div v-else class="overflow-auto border-t border-vecto-line">
					<table class="w-full border-collapse">
						<thead>
							<tr>
								<th v-for="h in HEADS" :key="h" scope="col" :class="TH">{{ h }}</th>
							</tr>
						</thead>
						<tbody>
							<tr
								v-for="m in data.models"
								:key="m.name"
								tabindex="0"
								:class="[ROW, editing?.name === m.name ? 'bg-vecto-hover' : '']"
								class="cursor-pointer hover:bg-vecto-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-vecto-signal"
								@click="edit(m)"
								@keydown.enter.prevent="edit(m)"
							>
								<td :class="[TD, 'font-medium', !m.enabled && 'text-vecto-ink-muted']">
									{{ m.title }}
								</td>
								<td :class="TD">{{ m.provider_label }}</td>
								<td :class="[TD, 'font-mono text-meta']">{{ m.model_id }}</td>
								<td :class="TD">
									<span
										v-if="m.tag"
										class="rounded-2 border border-vecto-line px-1 text-label text-vecto-ink-muted"
										>{{ __(m.tag) }}</span
									>
								</td>
								<td :class="[TD, 'max-w-48 truncate']">{{ whoCanUse(m.roles) }}</td>
								<td :class="[TD, 'max-w-40 truncate']">
									{{ m.default_for.join(", ") || "—" }}
								</td>
								<td :class="TD">
									<ToneBadge
										:label="m.enabled ? __('Active') : __('Off')"
										:tone="m.enabled ? 'success' : 'neutral'"
									/>
								</td>
							</tr>
						</tbody>
					</table>
				</div>
			</section>

			<section
				class="flex flex-col gap-3 rounded-4 border border-vecto-line px-3.5 py-3"
				:aria-label="__('Chat Defaults')"
				data-part="vecto.settings.ai_models.defaults"
			>
				<h2 class="font-semibold">{{ __("Chat Defaults") }}</h2>
				<div class="grid max-w-3xl grid-cols-1 gap-3 md:grid-cols-2">
					<label class="flex flex-col gap-1">
						<span :class="LBL">{{ __("Default Model") }}</span>
						<Select
							:model-value="defaults.chat_model || NO_MODEL"
							:options="modelOptions"
							@update:model-value="
								(v: unknown) =>
									(defaults.chat_model = v === NO_MODEL || !v ? null : String(v))
							"
						/>
					</label>
					<label class="flex flex-col gap-1">
						<span :class="LBL">{{ __("If a Provider Fails") }}</span>
						<Select v-model="defaults.chat_on_failure" :options="failureOptions" />
					</label>
					<label class="flex items-start gap-2.5">
						<Switch
							:model-value="!!defaults.chat_let_choose"
							@update:model-value="(v: boolean) => (defaults.chat_let_choose = v ? 1 : 0)"
						/>
						<span>
							<span class="font-medium">{{ __("Let People Choose a Model") }}</span>
							<span :class="HELP" class="block">{{
								__("Off: everyone uses the default for their role")
							}}</span>
						</span>
					</label>
					<label class="flex flex-col gap-1">
						<span :class="LBL">{{ __("Tool Calls per Answer") }}</span>
						<TextInput v-model="defaults.chat_max_tool_calls" type="number" inputmode="numeric" />
					</label>
					<label class="flex flex-col gap-1" data-part="vecto.settings.ai_models.daily_tokens">
						<span :class="LBL">{{ __("Daily Tokens per User") }}</span>
						<TextInput v-model="defaults.chat_daily_tokens" type="number" inputmode="numeric" />
						<span :class="HELP">{{
							__("Company keys only; resets at midnight. Own keys aren't counted.")
						}}</span>
					</label>
				</div>
				<p :class="HELP">{{ __("Set each role's default on the model (Default For).") }}</p>
				<div>
					<Button
						variant="solid"
						:label="__('Save Defaults')"
						:disabled="!Object.keys(defaultValues).length"
						@click="savingDefaults = true"
					/>
				</div>
			</section>

			<PersonalKeysSection
				:personal="data.personal"
				:roles="data.roles"
				:modified="data.modified"
				@saved="onSaved()"
			/>
		</template>

		<template #side>
			<aside
				v-if="editing && data"
				class="flex w-[22rem] shrink-0 flex-col overflow-y-auto border-l border-vecto-line bg-vecto-raised"
				:aria-label="editing.title"
				data-part="vecto.settings.ai_models.form"
				@keydown.esc="editing = null"
			>
				<div class="flex items-center gap-2 border-b border-vecto-line px-3.5 py-2.5">
					<h2 class="flex-1 truncate font-semibold">{{ editing.title }}</h2>
					<Button
						variant="ghost"
						icon="lucide-x"
						:aria-label="__('Close')"
						:tooltip="__('Close (Esc)')"
						@click="editing = null"
					/>
				</div>
				<div class="flex flex-col gap-3 px-3.5 py-3">
					<label class="flex flex-col gap-1">
						<span :class="LBL">{{ __("Display Name") }}</span>
						<TextInput
							v-model="draft.display_name"
							:placeholder="editing.flow_title"
							maxlength="140"
						/>
					</label>
					<div class="grid grid-cols-2 gap-3">
						<div class="flex flex-col gap-1">
							<span :class="LBL">{{ __("Provider") }}</span>
							<span class="py-1">{{ editing.provider_label }}</span>
						</div>
						<label class="flex flex-col gap-1">
							<span :class="LBL">{{ __("Tag") }}</span>
							<Select
								:model-value="draft.tag || NO_TAG"
								:options="TAG_OPTIONS"
								@update:model-value="
									(v: unknown) => (draft.tag = v === NO_TAG || !v ? '' : String(v))
								"
							/>
						</label>
					</div>
					<div class="flex flex-col gap-1">
						<span :class="LBL">{{ __("Model ID") }}</span>
						<span class="break-all font-mono text-meta">{{ editing.model_id }}</span>
					</div>
					<label class="flex flex-col gap-1">
						<span :class="LBL">{{ __("Shown Under the Name") }}</span>
						<TextInput v-model="draft.note" maxlength="140" />
					</label>
					<RoleChips
						:label="__('Who Can Use')"
						:roles="roleChoices"
						:model-value="draft.roles"
						:hint="__('None: TMS Admins only. All Roles: everyone who uses Vecto.')"
						@update:model-value="(v: string[]) => (draft.roles = v)"
					/>
					<RoleChips
						:label="__('Default For')"
						:roles="data.roles"
						:model-value="draft.default_for"
						:hint="__('These roles start new chats with this model. A role has one default.')"
						@update:model-value="(v: string[]) => (draft.default_for = v)"
					/>
					<label class="flex items-start gap-2.5">
						<Switch v-model="draft.reads_files" />
						<span>
							<span class="font-medium">{{ __("Reads Images and PDFs") }}</span>
							<span :class="HELP" class="block">{{
								__("For files in chat, which come in a later release")
							}}</span>
						</span>
					</label>
					<label class="flex items-center gap-2.5">
						<Switch v-model="draft.enabled" />
						<span class="font-medium">{{ __("Active") }}</span>
					</label>
				</div>
				<div class="flex justify-end gap-2 border-t border-vecto-line px-3.5 py-2.5">
					<Button :label="__('Cancel')" @click="editing = null" />
					<Button
						variant="solid"
						:label="__('Save Model')"
						:disabled="!Object.keys(values).length"
						@click="savingModel = true"
					/>
				</div>
			</aside>
		</template>

		<ConnectProviderDialog
			v-if="connectKind"
			:key="connectKind"
			:open="!!connectKind"
			:kind="connectKind"
			:saved="data?.providers.find((p) => p.kind === connectKind) ?? null"
			@update:open="(v: boolean) => !v && (connectKind = null)"
			@done="onConnected"
		/>
		<WritePreviewDialog
			v-if="editing && savingModel"
			v-model:open="savingModel"
			method="vecto.api.ai_models.save_model"
			:args="{ name: editing.name, values, version: editing.version }"
			:pin="pinDefaultsFrom"
			:title="__('Save {0}', [editing.title])"
			:confirm-label="__('Save Model')"
			:label="(f: string) => LABELS[f] ?? f"
			:show="(_f: string, v: unknown) => shown(v)"
			@done="onSaved(true)"
		>
			<template #preview="{ result }">
				<ul v-if="notesOf(result).length" class="list-disc pl-4 text-vecto-ink-secondary">
					<li v-for="(n, i) in notesOf(result)" :key="i">{{ n }}</li>
				</ul>
			</template>
		</WritePreviewDialog>
		<WritePreviewDialog
			v-if="savingDefaults && data"
			v-model:open="savingDefaults"
			method="vecto.api.ai_models.save_defaults"
			:args="{ values: defaultValues, modified: data.modified }"
			:title="__('Save Chat Defaults')"
			:confirm-label="__('Save Defaults')"
			:label="(f: string) => LABELS[f] ?? f"
			:show="(f: string, v: unknown) => (f === 'chat_model' ? modelTitle(v) : shown(v))"
			@done="onSaved()"
		/>
		<WritePreviewDialog
			v-if="writing"
			:open="!!writing"
			:method="writing.method"
			:args="writing.kind === 'key' ? { ...writing.args, api_key: newKey } : writing.args"
			:title="writing.title"
			:confirm-label="writing.confirm"
			:disabled="writing.kind === 'key' && !newKey.trim()"
			:pin="writing.kind === 'fetch' ? pinFetched : pinVersion"
			:label="(f: string) => LABELS[f] ?? f"
			:show="(_f: string, v: unknown) => shown(v)"
			@update:open="(v: boolean) => !v && (writing = null)"
			@done="onSaved()"
		>
			<template v-if="writing.kind === 'key'" #default>
				<label class="flex max-w-sm flex-col gap-1">
					<span :class="LBL">{{ __("API Key") }}</span>
					<TextInput v-model="newKey" type="password" autocomplete="new-password" />
					<span :class="HELP">{{ __("Hidden after saving. Never shown again.") }}</span>
				</label>
			</template>
			<template #preview="{ result }">
				<ul v-if="notesOf(result).length" class="list-disc pl-4 text-vecto-ink-secondary">
					<li v-for="(n, i) in notesOf(result)" :key="i">{{ n }}</li>
				</ul>
			</template>
		</WritePreviewDialog>
	</SettingsFrame>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue"
import { Button, Dropdown, Select, Switch, TextInput, toast } from "frappe-ui"
import EmptyState from "@/components/EmptyState.vue"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import ConnectProviderDialog from "@/components/settings/ConnectProviderDialog.vue"
import PersonalKeysSection from "@/components/settings/PersonalKeysSection.vue"
import RoleChips from "@/components/settings/RoleChips.vue"
import SettingsFrame from "@/components/settings/SettingsFrame.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { ApiError, get, post, type ApiError as ApiErrorType } from "@/api"
import {
	KINDS,
	TAGS,
	modelDraft,
	modelValues,
	providerBadge,
	shownKey,
	whoCanUse,
	type AiModel,
	type AiModelsData,
	type AiProvider,
	type ModelDraft,
	type ProviderKind,
} from "@/modules/aiModels"
import { useLive } from "@/realtime"
import type { WriteResult } from "@/writeFlow"
import { ROW, TD, TH, notesOf, shown } from "@/settings"
import { useChat } from "@/stores/chat"
import { __ } from "@/translate"

const LBL = "text-meta text-vecto-ink-muted"
const HELP = "text-label text-vecto-ink-muted"
const NO_TAG = "none"
const NO_MODEL = "none"
// Everyone who uses Vecto: chat lets a model with this role be used by every desk user.
const ALL_ROLES = "Desk User"
const TAG_OPTIONS = [{ label: __("No Tag"), value: NO_TAG }, ...TAGS.map((t) => ({ label: __(t), value: t }))]
const HEADS = [
	__("Model"),
	__("Provider"),
	__("Model ID"),
	__("Tag"),
	__("Who Can Use"),
	__("Default For"),
	__("Active"),
]
const LABELS: Record<string, string> = {
	display_name: __("Display Name"),
	tag: __("Tag"),
	note: __("Shown Under the Name"),
	roles: __("Who Can Use"),
	default_for: __("Default For"),
	enabled: __("Active"),
	reads_files: __("Reads Images and PDFs"),
	sort_order: __("Order"),
	api_key: __("Key"),
	provider: __("Provider"),
	chat_model: __("Default Model"),
	chat_on_failure: __("If a Provider Fails"),
	chat_let_choose: __("Let People Choose a Model"),
	chat_max_tool_calls: __("Tool Calls per Answer"),
	chat_daily_tokens: __("Daily Tokens per User"),
}

type Write = {
	kind: "key" | "toggle" | "fetch"
	method: string
	args: Record<string, unknown>
	title: string
	confirm: string
}

const chat = useChat()
const data = ref<AiModelsData | null>(null)
const loading = ref(false)
const error = ref<ApiErrorType | null>(null)
const editing = ref<AiModel | null>(null)
const draft = ref<ModelDraft>({
	display_name: "",
	tag: "",
	note: "",
	roles: [],
	default_for: [],
	enabled: false,
	reads_files: false,
})
const savingModel = ref(false)
const savingDefaults = ref(false)
const connectKind = ref<ProviderKind | null>(null)
const writing = ref<Write | null>(null)
const newKey = ref("")
const testingKind = ref<ProviderKind | null>(null)
const defaults = ref<AiModelsData["defaults"]>({
	chat_model: null,
	chat_on_failure: "Show the Problem",
	chat_let_choose: 1,
	chat_max_tool_calls: 10,
	chat_daily_tokens: 200000,
})

const values = computed(() => (editing.value ? modelValues(editing.value, draft.value) : {}))
const roleChoices = computed(() => [ALL_ROLES, ...(data.value?.roles ?? [])])
const addOptions = computed(() =>
	KINDS.map((k) => ({ label: k.label, description: k.hint, onClick: () => (connectKind.value = k.kind) })),
)
const modelOptions = computed(() => [
	{ label: __("None"), value: NO_MODEL },
	...(data.value?.models ?? []).filter((m) => m.enabled).map((m) => ({ label: m.title, value: m.name })),
])
const failureOptions = computed(() =>
	(data.value?.on_failure_options ?? []).map((o) => ({ label: __(o), value: o })),
)
// Only the defaults that differ from what's saved.
const defaultValues = computed(() => {
	const saved = data.value?.defaults
	if (!saved) return {}
	const out: Record<string, unknown> = {}
	const now = defaults.value
	if ((now.chat_model || null) !== (saved.chat_model || null)) out.chat_model = now.chat_model || null
	if (now.chat_on_failure !== saved.chat_on_failure) out.chat_on_failure = now.chat_on_failure
	if (Number(now.chat_let_choose) !== Number(saved.chat_let_choose))
		out.chat_let_choose = now.chat_let_choose
	if (Number(now.chat_max_tool_calls) !== Number(saved.chat_max_tool_calls))
		out.chat_max_tool_calls = Number(now.chat_max_tool_calls)
	if (Number(now.chat_daily_tokens) !== Number(saved.chat_daily_tokens))
		out.chat_daily_tokens = Number(now.chat_daily_tokens)
	return out
})
const modelTitle = (v: unknown) =>
	data.value?.models.find((m) => m.name === v)?.title ?? (v ? String(v) : "—")

// Only the latest read lands: a slow earlier one (a live refresh) can't replace it.
let ticket = 0
async function load() {
	const mine = ++ticket
	loading.value = true
	try {
		const got = await get<AiModelsData>("vecto.api.ai_models.providers")
		if (mine !== ticket) return
		const dirty = defaultValues.value
		data.value = got
		error.value = null
		// Defaults being edited stay as typed; every other one follows what's saved now.
		defaults.value = { ...got.defaults, ...pick(defaults.value, Object.keys(dirty)) }
		const open = editing.value && got.models.find((m) => m.name === editing.value?.name)
		if (open && !Object.keys(values.value).length) {
			editing.value = open
			draft.value = modelDraft(open)
		} else if (editing.value && !open) editing.value = null
	} catch (e) {
		if (mine === ticket) error.value = e as ApiErrorType
	} finally {
		if (mine === ticket) loading.value = false
	}
}

function pick<T extends object>(from: T, keys: string[]): Partial<T> {
	return Object.fromEntries(keys.map((k) => [k, from[k as keyof T]])) as Partial<T>
}

function edit(m: AiModel) {
	editing.value = m
	draft.value = modelDraft(m)
}

function startWrite(kind: Write["kind"], p: AiProvider) {
	newKey.value = ""
	if (kind === "fetch") {
		writing.value = {
			kind,
			method: "vecto.api.ai_models.fetch_models",
			args: { kind: p.kind },
			title: __("Fetch {0} Models", [p.label]),
			confirm: __("Add Models"),
		}
	} else if (kind === "toggle") {
		const on = p.state === "off"
		writing.value = {
			kind,
			method: "vecto.api.ai_models.set_provider_key",
			args: { kind: p.kind, enabled: on },
			title: on ? __("Turn On {0}", [p.label]) : __("Turn Off {0}", [p.label]),
			confirm: on ? __("Turn On") : __("Turn Off"),
		}
	} else {
		writing.value = {
			kind,
			method: "vecto.api.ai_models.set_provider_key",
			args: { kind: p.kind },
			title: p.key_set ? __("Replace {0} Key", [p.label]) : __("Add {0} Key", [p.label]),
			confirm: __("Save Key"),
		}
	}
}

// Confirm moves a role's default only from the models the preview named.
const pinDefaultsFrom = (r: WriteResult) => ({
	defaults_from: (r as WriteResult & { defaults_from?: string[] }).defaults_from,
})
// Confirm saves at the provider the preview read: one changed in between (another address) is refused.
const pinVersion = (r: WriteResult) => ({ version: (r as WriteResult & { version?: string }).version })
// Confirm adds only the models the preview listed: a provider list that changed in between is refused.
const pinFetched = (r: WriteResult) => ({
	model_ids: (r as WriteResult & { model_ids?: string[] }).model_ids ?? [],
})

async function testSaved(p: AiProvider) {
	testingKind.value = p.kind
	try {
		const got = await post<{ ok: boolean; models: unknown[]; errors: { message: string }[] }>(
			"vecto.api.ai_models.test_provider",
			{ kind: p.kind }, // the saved key at its saved address, read on the server (cards show it without its path)
		)
		if (got.ok) toast.success(__("{0} connected: {1} models found", [p.label, got.models.length]))
		else toast.error(got.errors[0]?.message ?? __("Couldn't connect"))
	} catch (e) {
		toast.error(e instanceof ApiError ? e.message : __("Couldn't connect"))
	} finally {
		testingKind.value = null
	}
}

/** `model`: the side form's own save, whose draft starts again from what's saved. Any other save keeps its edits. */
async function onSaved(model = false) {
	savingModel.value = false
	savingDefaults.value = false
	writing.value = null
	newKey.value = ""
	toast.success(__("Saved"))
	if (model) {
		const open = editing.value?.name
		editing.value = null
		await load()
		const row = data.value?.models.find((m) => m.name === open)
		if (row) edit(row)
	} else await load()
	void chat.loadStatus(true) // the picker and the default change at once
}

async function onConnected() {
	connectKind.value = null
	toast.success(__("Provider connected"))
	await load()
	void chat.loadStatus(true)
}

onMounted(load)
useLive(load, () => ({ doctypes: ["Vecto AI Model", "Flow Model", "Flow Provider"] }))
</script>
