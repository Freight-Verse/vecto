<template>
	<!-- Look Up (brief 0027): find the carrier in FMCSA by USDOT or MC number and fill the fields below. Shown only
	     when the registry is set up. -->
	<div
		data-part="vecto.carrier.new.lookup"
		class="flex flex-col gap-2 rounded-4 bg-vecto-surface px-3 py-2.5"
	>
		<form class="flex items-end gap-2" @submit.prevent="lookUp">
			<label class="flex min-w-0 flex-1 flex-col gap-0.75">
				<span class="text-meta text-vecto-ink-muted">{{ __("USDOT or MC Number") }}</span>
				<TextInput v-model="query" :placeholder="__('2894410 or MC-731552')" />
			</label>
			<Button type="submit" :label="__('Look Up')" :loading="busy" :disabled="!lookupQuery(query)" />
		</form>
		<div v-if="error" role="alert" class="text-vecto-danger-ink">
			{{ error.message }}<span v-if="error.hint" class="block opacity-80">{{ error.hint }}</span>
		</div>
		<p v-else-if="matches && !matches.length" class="text-vecto-ink-secondary">
			{{ __("FMCSA has no carrier with this number.") }}
		</p>
		<div
			v-for="m in matches ?? []"
			:key="m.dot_number"
			class="flex items-center gap-2 rounded-3 border border-vecto-line bg-vecto-raised px-2.5 py-2"
		>
			<div class="min-w-0 flex-1">
				<div class="truncate font-medium">
					{{ m.legal_name
					}}<span v-if="m.dba_name" class="text-vecto-ink-muted"> · {{ m.dba_name }}</span>
				</div>
				<div class="truncate text-label text-vecto-ink-muted">
					USDOT {{ m.dot_number }} · {{ [m.city, m.state].filter(Boolean).join(", ") || "—" }} ·
					{{
						m.allowed_to_operate === false
							? __("Not allowed to operate")
							: __("Authority {0}", [__(m.authority_status)])
					}}
				</div>
			</div>
			<RouterLink
				v-if="m.existing_carrier"
				:to="{ name: 'carrier', params: { carrierId: m.existing_carrier.name } }"
				class="shrink-0 text-vecto-ink-secondary underline-offset-2 hover:underline"
				@click="emit('opened')"
				>{{ __("Already in Vecto: {0}", [m.existing_carrier.carrier_name]) }}</RouterLink
			>
			<Button v-else :label="__('Use These Details')" @click="use(m)" />
		</div>
	</div>
</template>

<script setup lang="ts">
import { ref } from "vue"
import { Button, TextInput } from "frappe-ui"
import { ApiError, get } from "@/api"
import { __ } from "@/translate"
import { LOOKUP_METHOD, lookupQuery, matchValues, type RegistryMatch } from "./fmcsaCheck"

const props = defineProps<{ fill: (values: Record<string, string | null>) => void }>()
const emit = defineEmits<{ opened: [] }>()

const query = ref("")
const busy = ref(false)
const matches = ref<RegistryMatch[] | null>(null)
const error = ref<{ message: string; hint?: string | null } | null>(null)

async function lookUp() {
	const args = lookupQuery(query.value)
	if (!args || busy.value) return
	busy.value = true
	error.value = null
	matches.value = null
	try {
		matches.value = (await get<{ matches: RegistryMatch[] }>(LOOKUP_METHOD, args)).matches
	} catch (e) {
		error.value = e instanceof ApiError ? e.errors[0] : { message: String(e) }
	} finally {
		busy.value = false
	}
}

function use(match: RegistryMatch) {
	props.fill(matchValues(match))
}
</script>
