<template>
	<!-- Settings · My AI Models (brief 0050 part 2, board 132): the company models this person can use, their own keys
	     with the models each turns on, what changes with an own key, and the model new chats start with. Only their own
	     keys are shown, and only their last four characters. Every change shows a preview first. -->
	<SettingsFrame
		page="settings-my-ai-models"
		part="vecto.settings.my_ai_models"
		:title="__('My AI Models')"
	>
		<div v-if="loading && !data" class="h-40 animate-pulse rounded-4 bg-vecto-line" aria-busy="true" />
		<ErrorState v-else-if="error && !data" :error="error" @retry="load" />
		<template v-else-if="data">
			<section
				class="rounded-4 border border-vecto-line"
				:aria-label="__('Company Models You Can Use')"
				data-part="vecto.settings.my_ai_models.company"
			>
				<div class="flex items-center gap-3 px-3.5 py-2.5">
					<h2 class="flex-1 font-semibold">{{ __("Company Models You Can Use") }}</h2>
					<span class="text-meta text-vecto-ink-muted">{{
						__("Paid by your company · set by your admin")
					}}</span>
				</div>
				<EmptyState
					v-if="!data.company_models.length"
					:title="__('No Company Models')"
					:description="__('Your roles allow no company model yet. Ask a TMS Admin.')"
				/>
				<div v-else class="overflow-auto border-t border-vecto-line">
					<table class="w-full border-collapse">
						<thead>
							<tr>
								<th v-for="h in HEADS" :key="h" scope="col" :class="TH">{{ h }}</th>
							</tr>
						</thead>
						<tbody>
							<tr v-for="m in data.company_models" :key="m.name" :class="ROW">
								<td :class="[TD, 'font-medium']">{{ m.title }}</td>
								<td :class="TD">{{ providerLabel(m.provider) }}</td>
								<td :class="TD">
									<span
										v-if="m.tag"
										class="rounded-2 border border-vecto-line px-1 text-label text-vecto-ink-muted"
										>{{ __(m.tag) }}</span
									>
								</td>
								<td :class="[TD, 'text-vecto-ink-secondary']">{{ m.note || "—" }}</td>
							</tr>
						</tbody>
					</table>
				</div>
				<p
					v-if="data.unavailable.length"
					:class="HELP"
					class="border-t border-vecto-line px-3.5 py-2"
				>
					{{ unavailableNote(data.unavailable) }}
				</p>
			</section>

			<section
				class="flex flex-col gap-3 rounded-4 border border-vecto-line px-3.5 py-3"
				:aria-label="__('Your Own Keys')"
				data-part="vecto.settings.my_ai_models.keys"
			>
				<div class="flex items-center gap-3">
					<h2 class="flex-1 font-semibold">{{ __("Your Own Keys") }}</h2>
					<Button
						v-if="data.can_add && freeKinds.length"
						:label="__('Add Key')"
						data-part="vecto.settings.my_ai_models.add"
						@click="startAdd"
					/>
				</div>
				<p v-if="!data.can_add" :class="HELP">
					{{
						__(
							"Personal keys aren't on for your role. A TMS Admin turns them on in Settings → AI Models.",
						)
					}}
				</p>
				<p v-else-if="!data.keys.length" :class="HELP">
					{{
						__(
							"Add your own Anthropic or OpenAI key to chat with its models, billed to your account.",
						)
					}}
				</p>
				<div
					v-for="k in data.keys"
					:key="k.kind"
					class="flex flex-col gap-2 rounded-4 border border-vecto-line px-3.5 py-3"
					:data-kind="k.kind"
				>
					<div class="flex flex-wrap items-center gap-2">
						<span class="font-semibold">{{ k.label }}</span>
						<ToneBadge
							:label="data.can_add ? __('Connected') : __('Not Used')"
							:tone="data.can_add ? 'success' : 'neutral'"
						/>
						<span class="font-mono text-meta text-vecto-ink-muted">
							{{ __("Key {0} · added {1}", [shownOwnKey(k), formatDay(k.added)]) }}
						</span>
						<span class="flex-1" />
						<Button
							v-if="data.can_add"
							:label="__('Test')"
							:loading="testing === k.kind"
							@click="testSaved(k)"
						/>
						<Button
							variant="ghost"
							theme="red"
							:label="__('Remove Key')"
							@click="writing = { kind: 'remove', key: k }"
						/>
					</div>
					<div :class="HELP">{{ __("Models from this key") }}</div>
					<label v-for="m in k.models" :key="m.model_id" class="flex items-center gap-2.5">
						<Switch
							:model-value="isOn(k, m)"
							:disabled="!data.can_add"
							@update:model-value="(v: boolean) => toggle(k, m, v)"
						/>
						<span class="font-medium">{{ shownTitle(k.models)(m) }}</span>
						<span :class="HELP">{{
							ownModelNote({ enabled: isOn(k, m), company: m.company })
						}}</span>
					</label>
					<div v-if="dirtyKinds.includes(k.kind)">
						<Button
							variant="solid"
							:label="__('Save Models')"
							@click="writing = { kind: 'models', key: k }"
						/>
					</div>
				</div>
			</section>

			<section
				class="flex flex-col gap-1.5 rounded-4 border border-vecto-line px-3.5 py-3"
				:aria-label="__('What Changes With Your Own Key')"
				data-part="vecto.settings.my_ai_models.changes"
			>
				<h2 class="font-semibold">{{ __("What Changes With Your Own Key") }}</h2>
				<ul class="list-disc pl-4.5 text-vecto-ink-secondary">
					<li>{{ __("The provider bills your account, not the company's.") }}</li>
					<li>
						{{
							__(
								"What you ask about, including company loads and customers, is sent to that provider.",
							)
						}}
					</li>
					<li>
						{{
							__(
								"Tool permissions, previews and the audit log stay the same. The audit log records that your key answered.",
							)
						}}
					</li>
					<li>{{ __("Your admin can see the token count, never the key.") }}</li>
				</ul>
			</section>
		</template>

		<template #side>
			<aside
				v-if="data"
				class="flex w-[22rem] shrink-0 flex-col gap-3 overflow-y-auto border-l border-vecto-line bg-vecto-raised px-3.5 py-3"
				:aria-label="__('Your Defaults')"
				data-part="vecto.settings.my_ai_models.defaults"
			>
				<h2 class="font-semibold">{{ __("Your Defaults") }}</h2>
				<label class="flex flex-col gap-1">
					<span :class="LBL">{{ __("Start New Chats With") }}</span>
					<Select
						:disabled="!data.defaults.choose"
						:model-value="startWith || ROLE_DEFAULT"
						:options="startOptions"
						@update:model-value="
							(v: unknown) => (startWith = v === ROLE_DEFAULT || !v ? null : String(v))
						"
					/>
				</label>
				<span v-if="!data.defaults.choose" :class="HELP">{{
					__("Everyone starts with their role's default: your admin turned off choosing a model.")
				}}</span>
				<div class="flex flex-col gap-1">
					<span :class="LBL">{{ __("If Your Key Fails") }}</span>
					<span class="rounded-3 bg-vecto-surface px-2.5 py-1.5">{{
						__(data.defaults.on_failure)
					}}</span>
					<span :class="HELP">{{ __("Set by your admin.") }}</span>
				</div>
				<div>
					<Button
						variant="solid"
						:label="__('Save Defaults')"
						:disabled="
							!data.defaults.choose || startWith === (data.defaults.default_model || null)
						"
						@click="writing = { kind: 'default' }"
					/>
				</div>
			</aside>
		</template>

		<WritePreviewDialog
			v-if="adding"
			v-model:open="adding"
			method="vecto.api.ai_keys.save"
			:args="{ kind: addKind, api_key: newKey, models: turnedOn(listed, addOn) }"
			:title="__('Add Your Own Key')"
			:confirm-label="__('Add Key')"
			:disabled="!newKey.trim() || !listed.length"
			:label="(f: string) => LABELS[f] ?? f"
			:show="(_f: string, v: unknown) => shown(v)"
			@done="onSaved"
		>
			<div class="flex flex-col gap-3" data-part="vecto.settings.my_ai_models.add_form">
				<div class="grid grid-cols-2 gap-3">
					<label class="flex flex-col gap-1">
						<span :class="LBL">{{ __("Provider") }}</span>
						<Select v-model="addKind" :options="kindOptions" @update:model-value="kindChanged" />
					</label>
					<label class="flex flex-col gap-1">
						<span :class="LBL">{{ __("API Key") }}</span>
						<TextInput
							v-model="newKey"
							type="password"
							autocomplete="new-password"
							@update:model-value="listed = []"
						/>
					</label>
				</div>
				<div class="flex items-center gap-2">
					<Button
						:label="__('Test')"
						:disabled="!newKey.trim()"
						:loading="testing === 'new'"
						@click="testNew"
					/>
					<span :class="HELP">{{ __("Hidden after saving. Never shown again.") }}</span>
				</div>
				<ErrorState v-if="testError" :error="testError" />
				<div v-if="listed.length" class="flex flex-col gap-1.5">
					<span :class="LBL">{{ __("Models Found") }}</span>
					<label v-for="m in listed" :key="m.model_id" class="flex items-center gap-2.5">
						<Switch
							:model-value="addOn.has(m.model_id)"
							@update:model-value="(v: boolean) => setAdd(m.model_id, v)"
						/>
						<span class="font-medium">{{ shownTitle(listed)(m) }}</span>
						<span :class="HELP">{{
							ownModelNote({ enabled: addOn.has(m.model_id), company: m.company })
						}}</span>
					</label>
				</div>
			</div>
			<template #preview="{ result }">
				<ul v-if="notesOf(result).length" class="list-disc pl-4 text-vecto-ink-secondary">
					<li v-for="(n, i) in notesOf(result)" :key="i">{{ n }}</li>
				</ul>
			</template>
		</WritePreviewDialog>
		<WritePreviewDialog
			v-if="writing"
			:open="!!writing"
			:method="WRITES[writing.kind].method"
			:args="writeArgs"
			:title="WRITES[writing.kind].title"
			:confirm-label="WRITES[writing.kind].confirm"
			:label="(f: string) => LABELS[f] ?? f"
			:show="(_f: string, v: unknown) => shown(v)"
			@update:open="(v: boolean) => !v && (writing = null)"
			@confirming="committed = writing"
			@done="onSaved"
		>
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
import { Button, Select, Switch, TextInput, toast } from "frappe-ui"
import EmptyState from "@/components/EmptyState.vue"
import ErrorState from "@/components/ErrorState.vue"
import ToneBadge from "@/components/ToneBadge.vue"
import SettingsFrame from "@/components/settings/SettingsFrame.vue"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { ApiError, get, post, type ApiError as ApiErrorType, type VectoError } from "@/api"
import { distinctTitles, modelId } from "@/chat"
import { formatDay } from "@/list/format"
import {
	firstOn,
	ownModelNote,
	shownOwnKey,
	turnedOn,
	unavailableNote,
	type ListedModel,
	type MyAiModels,
	type OwnKey,
	type OwnKind,
	type OwnModel,
} from "@/modules/aiKeys"
import { useLive } from "@/realtime"
import { ROW, TD, TH, notesOf, shown } from "@/settings"
import { useChat } from "@/stores/chat"
import { __ } from "@/translate"

const LBL = "text-meta text-vecto-ink-muted"
const HELP = "text-label text-vecto-ink-muted"
const ROLE_DEFAULT = "role"
const HEADS = [__("Model"), __("Provider"), __("Tag"), __("Note")]
const LABELS: Record<string, string> = {
	provider_kind: __("Provider"),
	api_key: __("Key"),
	models: __("Shows in My Models"),
	default_model: __("Start New Chats With"),
}
const WRITES = {
	remove: { method: "vecto.api.ai_keys.remove", title: __("Remove Your Key"), confirm: __("Remove Key") },
	models: { method: "vecto.api.ai_keys.save", title: __("Save Your Models"), confirm: __("Save Models") },
	default: {
		method: "vecto.api.ai_keys.save_defaults",
		title: __("Save Your Defaults"),
		confirm: __("Save Defaults"),
	},
}

type Write = { kind: "remove" | "models"; key: OwnKey } | { kind: "default" }

const chat = useChat()
const data = ref<MyAiModels | null>(null)
const loading = ref(false)
const error = ref<ApiErrorType | null>(null)
const writing = ref<Write | null>(null)
const committed = ref<Write | null>(null) // the write being confirmed, until onSaved has handled it
const testing = ref<OwnKind | "new" | null>(null)
// Switches being changed, per key: the Model IDs on, until saved.
const toggles = ref<Record<string, Set<string>>>({})
const startWith = ref<string | null>(null)
// Add Key: the provider, the key typed, the models a test found and the ones turned on.
const adding = ref(false)
const addKind = ref<OwnKind>("anthropic")
const newKey = ref("")
const listed = ref<ListedModel[]>([])
const addOn = ref<Set<string>>(new Set())
const testError = ref<ApiErrorType | null>(null)

const freeKinds = computed(() =>
	(data.value?.kinds ?? []).filter((k) => !data.value?.keys.some((x) => x.kind === k.kind)),
)
const kindOptions = computed(() => freeKinds.value.map((k) => ({ label: k.label, value: k.kind })))
// A title two models share shows the Model ID too, within a key and within each source.
function shownTitle<T extends { title: string; model_id: string }>(models: T[]) {
	return distinctTitles(
		models,
		(m) => m.title,
		(m) => m.model_id,
	)
}
const companyTitle = computed(() =>
	distinctTitles(
		(data.value?.choices ?? []).filter((m) => !m.own),
		(m) => m.title,
		(m) => m.name,
	),
)
const ownTitle = computed(() =>
	distinctTitles(
		(data.value?.choices ?? []).filter((m) => m.own),
		(m) => m.title,
		(m) => modelId(m.name),
	),
)
const startOptions = computed(() => {
	const role = data.value?.choices.find((m) => m.name === data.value?.defaults.role_default)
	// No role default: the first of their own models answers, on their key, and the option says so.
	const fallback = role
		? null
		: data.value?.choices.find((m) => m.own && m.name === data.value?.defaults.fallback)
	return [
		{
			label: role
				? __("My Role's Default ({0})", [role.title])
				: fallback
					? __("First of My Models ({0} · your key)", [ownTitle.value(fallback)])
					: __("My Role's Default"),
			value: ROLE_DEFAULT,
		},
		...(data.value?.choices ?? []).map((m) => ({
			label: m.own ? __("{0} · your key", [ownTitle.value(m)]) : companyTitle.value(m),
			value: m.name,
		})),
	]
})
const providerLabel = (name: string) => data.value?.kinds.find((k) => k.kind === name)?.label ?? name
const isOn = (k: OwnKey, m: OwnModel) => toggles.value[k.kind]?.has(m.model_id) ?? m.enabled
const dirtyKinds = computed(() =>
	Object.entries(toggles.value)
		.filter(([kind, on]) => {
			const key = data.value?.keys.find((k) => k.kind === kind)
			return key && key.models.some((m) => m.enabled !== on.has(m.model_id))
		})
		.map(([kind]) => kind),
)
const writeArgs = computed(() => {
	const w = writing.value
	if (!w) return {}
	if (w.kind === "remove") return { kind: w.key.kind }
	if (w.kind === "models")
		return { kind: w.key.kind, models: turnedOn(w.key.models, toggles.value[w.key.kind] ?? new Set()) }
	return { default_model: startWith.value }
})

function toggle(k: OwnKey, m: OwnModel, on: boolean) {
	const now = new Set(toggles.value[k.kind] ?? k.models.filter((x) => x.enabled).map((x) => x.model_id))
	if (on) now.add(m.model_id)
	else now.delete(m.model_id)
	toggles.value = { ...toggles.value, [k.kind]: now }
}

function setAdd(id: string, on: boolean) {
	const now = new Set(addOn.value)
	if (on) now.add(id)
	else now.delete(id)
	addOn.value = now
}

// Another provider: the key typed and its test go, so a key is never sent to a provider it isn't for.
function kindChanged() {
	newKey.value = ""
	listed.value = []
	addOn.value = new Set()
	testError.value = null
}

function startAdd() {
	addKind.value = freeKinds.value[0]?.kind ?? "anthropic"
	newKey.value = ""
	listed.value = []
	addOn.value = new Set()
	testError.value = null
	adding.value = true
}

type Tested = { ok: boolean; models: ListedModel[]; errors: VectoError[] }

async function testNew() {
	testing.value = "new"
	testError.value = null
	const kind = addKind.value
	const key = newKey.value
	try {
		const got = await post<Tested>("vecto.api.ai_keys.test", { kind, api_key: key })
		if (kind !== addKind.value || key !== newKey.value) return // changed while it was tested
		if (got.ok) {
			listed.value = got.models
			addOn.value = firstOn(got.models)
		} else testError.value = new ApiError(got.errors)
	} catch (e) {
		testError.value = e as ApiErrorType
	} finally {
		testing.value = null
	}
}

async function testSaved(k: OwnKey) {
	testing.value = k.kind
	try {
		const got = await post<Tested>("vecto.api.ai_keys.test", { kind: k.kind })
		if (got.ok) toast.success(__("{0} key works: {1} models", [k.label, got.models.length]))
		else toast.error(got.errors[0]?.message ?? __("Couldn't test the key"))
	} catch (e) {
		toast.error(e instanceof ApiError ? e.message : __("Couldn't test the key"))
	} finally {
		testing.value = null
	}
}

// Only the latest read lands: a slow earlier one (a live refresh) can't replace it.
let ticket = 0
async function load() {
	const mine = ++ticket
	loading.value = true
	try {
		const got = await get<MyAiModels>("vecto.api.ai_keys.mine")
		if (mine !== ticket) return
		const wasDefault = data.value?.defaults.default_model ?? null
		const editingDefault = data.value && startWith.value !== wasDefault
		data.value = got
		error.value = null
		if (!editingDefault) startWith.value = got.defaults.default_model
		// Switches being changed stay as set, for keys that are still there.
		toggles.value = Object.fromEntries(
			Object.entries(toggles.value).filter(([kind]) => got.keys.some((k) => k.kind === kind)),
		)
	} catch (e) {
		if (mine === ticket) error.value = e as ApiErrorType
	} finally {
		if (mine === ticket) loading.value = false
	}
}

async function onSaved() {
	// The dialog closes (clearing `writing`) before it says the write is done: the write is kept from Confirm.
	const w = committed.value ?? writing.value
	committed.value = null
	writing.value = null
	adding.value = false
	newKey.value = ""
	if (w && w.kind !== "default") {
		const rest = { ...toggles.value }
		delete rest[w.key.kind] // saved: the key's switches show what's stored again
		toggles.value = rest
	}
	toast.success(__("Saved"))
	if (w?.kind === "default")
		data.value = data.value && {
			...data.value,
			defaults: { ...data.value.defaults, default_model: startWith.value },
		}
	await load()
	void chat.loadStatus(true) // My Models and the default change at once
}

onMounted(load)
useLive(load, () => ({ doctypes: ["Vecto AI Personal Key", "Vecto AI Model", "Flow Model"] }))
</script>
