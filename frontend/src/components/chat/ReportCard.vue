<template>
	<!-- A table or chart answer (brief 0052, board 185): what it counts, the rows as they were for this person when
	     it was asked, and Save as Report, which saves the question, not these numbers. -->
	<section
		class="overflow-hidden rounded-4 border border-vecto-line bg-vecto-raised"
		:aria-label="reportHeading(part)"
		data-part="vecto.chat.report"
	>
		<header
			class="flex items-center gap-2 border-b border-vecto-line bg-vecto-surface px-3 py-2 text-meta"
		>
			<span class="min-w-0 flex-1 truncate font-medium text-vecto-ink">{{ reportHeading(part) }}</span>
			<span class="shrink-0 text-vecto-ink-muted">{{ __("{0} records", [part.total]) }}</span>
		</header>
		<div class="px-3 py-2">
			<p class="mb-2 text-label text-vecto-ink-muted" data-part="vecto.chat.report.about">
				{{ part.description.data }} · {{ countedText(part) }}
			</p>
			<ReportView :result="part" :show-as="part.show_as" />
		</div>
		<footer class="flex items-center gap-2 border-t border-vecto-line px-3 py-2">
			<span class="flex-1 text-label text-vecto-ink-muted">
				{{ __("Counted with your permissions when you asked.") }}
			</span>
			<RouterLink
				v-if="savedAs"
				:to="reportsUrl(savedAs)"
				class="text-meta font-medium text-vecto-ink underline-offset-2 hover:underline"
				data-part="vecto.chat.report.open"
			>
				{{ __("Open in Reports") }}
			</RouterLink>
			<Button
				v-else
				:label="__('Save as Report')"
				data-part="vecto.chat.report.save"
				@click="((saving = true), (dialogMade = true))"
			/>
		</footer>
		<!-- Made on the first Save as Report and kept: after a save whose answer was lost, reopening must send the same
		     key, or the report could be saved twice. -->
		<SaveReportDialog
			v-if="dialogMade"
			v-model:open="saving"
			:result="part"
			:conversation="conversation"
			:message="message"
			:chat-title="chatTitle"
			@saved="savedAs = $event"
		/>
	</section>
</template>

<script setup lang="ts">
import { ref } from "vue"
import { RouterLink } from "vue-router"
import { Button } from "frappe-ui"
import ReportView from "@/components/reports/ReportView.vue"
import SaveReportDialog from "@/components/reports/SaveReportDialog.vue"
import { countedText, reportHeading, reportsUrl, type ReportPart } from "@/modules/aiReports"
import { __ } from "@/translate"

defineProps<{ part: ReportPart; conversation: string | null; message: string; chatTitle?: string | null }>()
const saving = ref(false)
const dialogMade = ref(false)
const savedAs = ref<string | null>(null) // once saved, the card links to it instead of saving again
</script>
