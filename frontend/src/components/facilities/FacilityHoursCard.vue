<template>
	<!-- Hours (brief 0035, canvas board 82): the week as 24 cells a day, receiving dark and shipping-only light, the
	     schedule as text, and Edit Hours: from and to per day, in the facility's time zone. Saving goes through the
	     form's Save, which previews every change first. -->
	<section
		data-part="vecto.facility.form.hours"
		class="rounded-4 border border-vecto-line bg-vecto-raised px-3.5 py-3"
		aria-labelledby="vecto.facility.form.hours"
	>
		<div class="mb-2.5 flex items-center gap-3">
			<h2 id="vecto.facility.form.hours" class="flex-1 font-semibold">
				{{ __("Hours · {0}", [zoneLabel]) }}
			</h2>
			<span class="flex items-center gap-1.5 text-label text-vecto-ink-muted">
				<i class="size-2.5 rounded-1 bg-vecto-ink" aria-hidden="true" />{{ __("Receiving") }}
			</span>
			<span class="flex items-center gap-1.5 text-label text-vecto-ink-muted">
				<i class="size-2.5 rounded-1 bg-vecto-line-strong" aria-hidden="true" />{{
					__("Shipping Only")
				}}
			</span>
			<Button v-if="draft" :aria-pressed="editing" @click="editing = !editing">
				{{ editing ? __("Done Editing") : __("Edit Hours") }}
			</Button>
		</div>

		<div v-if="editing && draft" class="flex flex-col gap-1.5" data-part="vecto.facility.form.hours.edit">
			<div class="grid grid-cols-[48px_repeat(4,minmax(0,1fr))_auto] items-center gap-x-2 gap-y-1.5">
				<span />
				<span class="text-label text-vecto-ink-muted">{{ __("Receiving From") }}</span>
				<span class="text-label text-vecto-ink-muted">{{ __("To") }}</span>
				<span class="text-label text-vecto-ink-muted">{{ __("Shipping From") }}</span>
				<span class="text-label text-vecto-ink-muted">{{ __("To") }}</span>
				<span />
				<template v-for="(row, i) in draft" :key="row.day">
					<span>{{ SHORT_DAY[row.day as Day] }}</span>
					<TextInput
						v-for="f in HOURS_FIELDS"
						:key="f"
						type="time"
						step="900"
						:model-value="row[f] ?? ''"
						:aria-label="`${__(row.day)} ${FIELD_LABEL[f]}`"
						class="py-0"
						@update:model-value="(v: string) => (draft![i][f] = v || null)"
					/>
					<Button
						variant="ghost"
						:disabled="!open(row)"
						:aria-label="__('Closed on {0}', [__(row.day)])"
						:tooltip="__('Mark Closed')"
						@click="close(i)"
					>
						{{ __("Closed") }}
					</Button>
				</template>
			</div>
			<p class="text-label text-vecto-ink-muted">
				{{
					__(
						"Times in {0}. A To earlier than From runs past midnight. Leave both empty for closed. Loads already booked keep their appointments.",
						[zoneLabel],
					)
				}}
			</p>
		</div>

		<template v-else>
			<div role="img" :aria-label="ariaText">
				<div class="hours-grid mb-1">
					<span />
					<span v-for="h in 24" :key="h" class="text-label text-vecto-ink-muted">
						{{ (h - 1) % 6 === 0 ? String(h - 1).padStart(2, "0") : "" }}
					</span>
				</div>
				<div v-for="d in grid" :key="d.day" class="hours-grid mb-px">
					<span class="text-meta">{{ SHORT_DAY[d.day] }}</span>
					<i
						v-for="(c, h) in d.cells"
						:key="h"
						class="h-3.5 rounded-1"
						:class="
							c === 'receiving'
								? 'bg-vecto-ink'
								: c === 'shipping'
									? 'bg-vecto-line-strong'
									: 'bg-vecto-surface'
						"
					/>
				</div>
			</div>
			<p v-if="!shown.some(open)" class="mt-2 text-meta text-vecto-ink-muted">
				{{
					__("No hours yet. Stops here aren't checked against opening hours until there are some.")
				}}
			</p>
		</template>

		<dl class="mt-3 grid grid-cols-[88px_1fr] gap-x-3 gap-y-1">
			<dt class="text-label text-vecto-ink-muted">{{ __("Receiving") }}</dt>
			<dd>{{ scheduleText(shown, "receiving") }}</dd>
			<dt class="text-label text-vecto-ink-muted">{{ __("Shipping") }}</dt>
			<dd>{{ scheduleText(shown, "shipping") }}</dd>
			<dt class="text-label text-vecto-ink-muted">{{ __("Holidays") }}</dt>
			<dd>{{ holidayText }}</dd>
		</dl>
		<p class="mt-2 text-label text-vecto-ink-muted">
			{{
				__(
					"When a dispatcher sets a stop here, a closed day, a time outside these hours or a holiday is flagged in the save preview.",
				)
			}}
		</p>
	</section>
</template>

<script setup lang="ts">
import { computed, ref } from "vue"
import { Button, TextInput } from "frappe-ui"
import { HOURS_FIELDS } from "@/facilityEdit"
import { formatDay } from "@/list/format"
import { hourCells, scheduleText, SHORT_DAY, weekRows, zoneName, type Day } from "@/modules/facilities"
import { __ } from "@/translate"
import type { FacilityHours } from "@/types"

const props = defineProps<{
	hours: FacilityHours[] // saved
	timeZone: string | null
	holidayList: string | null
	holidays: { date: string; description: string }[]
}>()
// The form's draft hours (seven rows), or null when the user can't edit.
const draft = defineModel<FacilityHours[] | null>("draft", { required: true })

const editing = ref(false)
const FIELD_LABEL: Record<(typeof HOURS_FIELDS)[number], string> = {
	receiving_from: __("receiving from"),
	receiving_to: __("receiving to"),
	shipping_from: __("shipping from"),
	shipping_to: __("shipping to"),
}
const shown = computed(() => (draft.value ? draft.value : weekRows(props.hours)))
const grid = computed(() => hourCells(shown.value))
const zoneLabel = computed(() => __("{0} Time", [zoneName(props.timeZone)]))
const open = (r: FacilityHours) => HOURS_FIELDS.some((f) => r[f])
function close(i: number) {
	for (const f of HOURS_FIELDS) draft.value![i][f] = null
}
const ariaText = computed(
	() =>
		`${__("Receiving")}: ${scheduleText(shown.value, "receiving")}. ${__("Shipping")}: ${scheduleText(shown.value, "shipping")}.`,
)
const holidayText = computed(() => {
	if (!props.holidayList) return __("No Holiday List linked")
	if (!props.holidays.length) return __("None in the next 90 days ({0})", [props.holidayList])
	const days = props.holidays.slice(0, 4).map((h) => formatDay(h.date))
	const more = props.holidays.length > 4 ? ` ${__("and {0} more", [props.holidays.length - 4])}` : ""
	return __("Closed {0}{1}, from {2}", [days.join(", "), more, props.holidayList])
})
</script>

<style scoped>
.hours-grid {
	display: grid;
	grid-template-columns: 48px repeat(24, minmax(0, 1fr));
	gap: 1px;
	align-items: center;
}
</style>
