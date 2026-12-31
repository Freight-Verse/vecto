<template>
	<!-- Connect a provider (brief 0050, boards 179, 183, 184): the key (and an OpenAI-compatible server's Base URL),
	     Test Connection, the models found to turn on with their tags, the default for everyone, then the preview and
	     Connect. Nothing is saved until Connect; a key is never shown again. TMS Admins only. -->
	<WritePreviewDialog
		v-model:open="open"
		method="vecto.api.ai_models.connect"
		:args="args"
		:title="__('Connect {0}', [kindLabel(kind)])"
		:subtitle="__('For the whole company. Only TMS Admins can connect a provider.')"
		:confirm-label="__('Connect {0}', [kindLabel(kind)])"
		:disabled="!ready"
		:pin="pinDestinations"
		:label="(f: string) => LABELS[f] ?? f"
		:show="(_f: string, v: unknown) => shown(v)"
		@done="onDone"
	>
		<div class="flex flex-col gap-3" data-part="vecto.settings.ai_models.connect">
			<div :class="kind === 'openai_compatible' ? 'grid grid-cols-2 gap-3' : 'flex flex-col gap-3'">
				<label v-if="kind === 'openai_compatible'" class="flex flex-col gap-1">
					<span :class="LBL">{{ __("Base URL") }}</span>
					<TextInput
						v-model="baseUrl"
						placeholder="https://llm.example.com/v1"
						autocomplete="off"
					/>
					<span :class="HELP">{{
						__("The server must support /v1/models and /v1/chat/completions.")
					}}</span>
				</label>
				<label class="flex max-w-sm flex-col gap-1">
					<span :class="LBL">{{
						kind === "openai_compatible" ? __("API Key (Optional)") : __("API Key")
					}}</span>
					<TextInput
						v-model="apiKey"
						type="password"
						autocomplete="new-password"
						:placeholder="
							saved?.key_set ? __('Saved key {0}', [shownKey(saved)]) : __('Paste the key…')
						"
					/>
					<span :class="HELP">{{
						saved?.key_set
							? __("Leave empty to keep the saved key.")
							: kind === "openai_compatible"
								? __("Leave empty if the endpoint has no key.")
								: __("Hidden after saving. Never shown again.")
					}}</span>
				</label>
			</div>
			<label v-if="kind === 'openai_compatible'" class="flex max-w-sm flex-col gap-1">
				<span :class="LBL">{{ __("Model IDs (Optional)") }}</span>
				<TextInput v-model="modelIds" :placeholder="__('Fetched from /v1/models when empty')" />
			</label>
			<div class="flex items-center gap-2.5">
				<Button
					:label="__('Test Connection')"
					:loading="testing"
					:disabled="!canTest"
					data-part="vecto.settings.ai_models.test"
					@click="test"
				/>
				<span class="text-meta text-vecto-ink-muted">{{
					result && !stale
						? __("Tested just now")
						: result
							? __("Change the details and test again")
							: ""
				}}</span>
			</div>
			<p
				v-if="result && !stale && result.ok"
				role="status"
				class="flex items-center gap-2 rounded-4 bg-vecto-success-tint px-3 py-2 text-vecto-success-ink"
			>
				<span class="size-1.5 shrink-0 rounded-full bg-vecto-success" aria-hidden="true" />
				<span>
					<strong>{{ __("Connected.") }}</strong>
					{{ __("{0} models found with this key.", [result.models.length]) }}
				</span>
			</p>
			<p
				v-else-if="problem"
				role="alert"
				class="flex items-start gap-2 rounded-4 bg-vecto-danger-tint px-3 py-2 text-vecto-danger-ink"
				data-part="vecto.settings.ai_models.problem"
			>
				<span class="mt-1.5 size-1.5 shrink-0 rounded-full bg-vecto-danger" aria-hidden="true" />
				<span>
					<strong>{{ __("Couldn't connect.") }}</strong>
					{{ problem.message }} {{ problem.hint }}
				</span>
			</p>

			<template v-if="result?.ok && !stale && result.models.length">
				<div>
					<div class="font-medium">{{ __("Models to Turn On") }}</div>
					<div :class="HELP">
						{{
							__(
								"For TMS Admins at first. Change who can use each model in Settings · AI Models.",
							)
						}}
					</div>
				</div>
				<div class="max-h-64 overflow-auto rounded-4 border border-vecto-line">
					<table class="w-full border-collapse">
						<thead>
							<tr>
								<th scope="col" :class="TH">{{ __("Model") }}</th>
								<th scope="col" :class="[TH, 'w-32']">{{ __("Tag") }}</th>
								<th scope="col" :class="[TH, 'w-16']">{{ __("Tools") }}</th>
								<th scope="col" :class="[TH, 'w-20']">{{ __("Turn On") }}</th>
							</tr>
						</thead>
						<tbody>
							<tr v-for="m in result.models" :key="m.model_id">
								<td :class="TD">
									<div>{{ m.title }}</div>
									<div class="font-mono text-label text-vecto-ink-muted">
										{{ m.model_id }}
									</div>
								</td>
								<td :class="TD">
									<Select
										:model-value="tags[m.model_id] || NO_TAG"
										:options="TAG_OPTIONS"
										:aria-label="__('Tag for {0}', [m.title])"
										@update:model-value="
											(v: unknown) =>
												(tags[m.model_id] = v === NO_TAG || !v ? '' : String(v))
										"
									/>
								</td>
								<td :class="TD">
									{{ m.tools === null ? __("Not Known") : m.tools ? __("Yes") : __("No") }}
								</td>
								<td :class="TD">
									<Switch
										v-model="on[m.model_id]"
										:aria-label="__('Turn on {0}', [m.title])"
									/>
								</td>
							</tr>
						</tbody>
					</table>
				</div>
				<label class="flex max-w-sm flex-col gap-1">
					<span :class="LBL">{{ __("Default Model for Everyone") }}</span>
					<Select v-model="defaultModel" :options="defaultOptions" />
				</label>
				<p class="text-meta text-vecto-ink-muted">
					{{ __("{0} models to turn on", [chosen.length]) }}
				</p>
			</template>
		</div>
		<template #preview="{ result: done }">
			<ul
				v-if="notesOf(done).length"
				class="flex list-disc flex-col gap-1 pl-4 text-vecto-ink-secondary"
			>
				<li v-for="(n, i) in notesOf(done)" :key="i">{{ n }}</li>
			</ul>
			<p class="text-label text-vecto-ink-muted">
				{{ __("Saved to the audit log with your name. Keys are never shown again or logged.") }}
			</p>
		</template>
	</WritePreviewDialog>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue"
import { Button, Select, Switch, TextInput } from "frappe-ui"
import WritePreviewDialog from "@/components/loads/WritePreviewDialog.vue"
import { ApiError, post, type VectoError } from "@/api"
import {
	TAGS,
	chosenModels,
	kindLabel,
	looksLikeHttps,
	shownKey,
	typedIds,
	type AiProvider,
	type FoundModel,
	type ProviderKind,
} from "@/modules/aiModels"
import { notesOf, shown } from "@/settings"
import { __ } from "@/translate"
import type { WriteResult } from "@/writeFlow"

const props = defineProps<{ kind: ProviderKind; saved?: AiProvider | null }>()
// Confirm agrees only to where the preview said chats go.
// …and to the provider it read: one another admin changed since is refused.
const pinDestinations = (r: WriteResult) => {
	const got = r as WriteResult & { destinations?: string[]; version?: string }
	return { destinations: got.destinations ?? [], version: got.version }
}
const emit = defineEmits<{ done: [result: WriteResult] }>()
const open = defineModel<boolean>("open", { default: false })

type Tested = { ok: boolean; models: FoundModel[]; errors: (VectoError & { field?: string | null })[] }

const LBL = "text-meta text-vecto-ink-muted"
const HELP = "text-label text-vecto-ink-muted"
const TH =
	"border-b border-vecto-line bg-vecto-surface px-2.5 py-1.5 text-left text-meta font-medium text-vecto-ink-muted"
const TD = "border-b border-vecto-line px-2.5 py-1.5 align-middle [tr:last-child>&]:border-b-0"
const NO_TAG = "none"
const KEEP = "keep"
const TAG_OPTIONS = [{ label: __("No Tag"), value: NO_TAG }, ...TAGS.map((t) => ({ label: __(t), value: t }))]
const LABELS: Record<string, string> = {
	provider: __("Provider"),
	api_key: __("Key"),
	base_url: __("Base URL"),
	enabled: __("Models Turned On"),
	chat_model: __("Default Model"),
}

const apiKey = ref("")
// The saved address is shown without its path ("/…"): retype it whole to keep the saved key.
const savedUrl = props.saved?.base_url ?? ""
const baseUrl = ref(savedUrl.includes("…") ? "" : savedUrl)
const modelIds = ref("")
const testing = ref(false)
const result = ref<Tested | null>(null)
const problem = ref<VectoError | null>(null)
const testedWith = ref("")
const on = reactive<Record<string, boolean>>({})
const tags = reactive<Record<string, string>>({})
const defaultModel = ref(KEEP)

// What the last test was made with: a change afterwards needs a new test before Connect.
const details = computed(() =>
	JSON.stringify([props.kind, apiKey.value, baseUrl.value.trim(), modelIds.value]),
)
const stale = computed(() => !!result.value && testedWith.value !== details.value)
const canTest = computed(
	() =>
		!testing.value &&
		(props.kind === "openai_compatible"
			? looksLikeHttps(baseUrl.value)
			: !!apiKey.value.trim() || !!props.saved?.key_set),
)
const chosen = computed(() => (result.value ? chosenModels(result.value.models, on, tags) : []))
const ready = computed(() => !!result.value?.ok && !stale.value && chosen.value.length > 0)
const defaultOptions = computed(() => [
	{ label: __("Keep the Current Default"), value: KEEP },
	...chosen.value.map((m) => ({ label: m.title, value: m.model_id })),
])
const args = computed(() => ({
	kind: props.kind,
	api_key: apiKey.value.trim() || undefined,
	base_url: props.kind === "openai_compatible" ? baseUrl.value.trim() : undefined,
	models: chosen.value,
	default_model: defaultModel.value === KEEP ? undefined : defaultModel.value,
}))

// A default that's no longer turned on goes back to keeping the current one.
watch(chosen, (now) => {
	if (defaultModel.value !== KEEP && !now.some((m) => m.model_id === defaultModel.value))
		defaultModel.value = KEEP
})

let ticket = 0
async function test() {
	const mine = ++ticket
	const asked = details.value
	testing.value = true
	problem.value = null
	try {
		const got = await post<Tested>("vecto.api.ai_models.test_provider", {
			kind: props.kind,
			api_key: apiKey.value.trim() || undefined,
			base_url: props.kind === "openai_compatible" ? baseUrl.value.trim() : undefined,
			model_ids: props.kind === "openai_compatible" ? typedIds(modelIds.value) : undefined,
		})
		if (mine !== ticket) return
		result.value = got
		testedWith.value = asked
		problem.value = got.ok ? null : (got.errors[0] ?? null)
		if (got.ok) {
			// A short list starts on (board 179); a long one (a gateway's) starts off, so nothing is turned on unseen.
			for (const m of got.models) {
				on[m.model_id] = got.models.length <= 6 && !m.known
				tags[m.model_id] = m.tag
			}
		}
	} catch (e) {
		if (mine !== ticket) return
		result.value = null
		problem.value = e instanceof ApiError ? (e.errors[0] ?? { code: "FAILED", message: e.message }) : null
	} finally {
		if (mine === ticket) testing.value = false
	}
}

function onDone(done: WriteResult) {
	apiKey.value = "" // gone from the page once saved
	emit("done", done)
}
</script>
