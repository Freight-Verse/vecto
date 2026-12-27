import { computed, onBeforeUnmount, onMounted, ref, watch, type Ref } from "vue"
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRouter, type RouteLocationNormalized } from "vue-router"
import { dialog, toast } from "frappe-ui"
import { ApiError, get } from "@/api"
import { createRecordSave, errorsByField } from "@/loadEdit"
import { draftChanges, draftOf, type DraftShape, type RecordDraft } from "@/recordDraft"
import { useRecordTitle } from "@/recordTitle"
import { __ } from "@/translate"

// One record form (Carrier; brief 0022): load it, keep a draft of what the user edits, Save with a preview and one
// key, a stale-form banner, a guard against leaving with unsaved changes, ⌘S, and the tab in the URL.
export type RecordFormConfig<R> = {
	id: () => string // the record ID from the route
	getMethod: string // e.g. vecto.api.carrier.get
	updateMethod: string // e.g. vecto.api.carrier.update
	idArg: string // e.g. carrier_id
	conflictCode: string // e.g. CARRIER_CHANGED
	shape: DraftShape
	editable: (record: R) => boolean
	title: (record: R) => string
	routeName: string // e.g. carrier
	routeParam: string // e.g. carrierId
	tabs: string[] // tab values; the first has no URL suffix
	tab: () => string | undefined // the tab from the route
	noun: string // for the discard message, e.g. "carrier"
}

export function useRecordForm<R extends { modified: string }>(config: RecordFormConfig<R>) {
	const router = useRouter()
	const record = ref(null) as Ref<R | null>
	useRecordTitle(
		computed(() => (record.value ? config.title(record.value) : null)),
		() => router.currentRoute.value.path,
	)
	const error = ref<ApiError | null>(null)
	const original = ref<RecordDraft | null>(null)
	const draft = ref<RecordDraft | null>(null)
	const save = ref(
		createRecordSave(config.updateMethod, { [config.idArg]: config.id() }, config.conflictCode),
	)

	const changes = computed(() =>
		original.value && draft.value ? draftChanges(original.value, draft.value, config.shape) : {},
	)
	const dirty = computed(() => Object.keys(changes.value).length > 0)
	const fieldErrors = computed(() => errorsByField(save.value.state.errors))
	const errorList = computed(() => save.value.state.errors.map((e) => e.message))

	// keepEdits: the user's edits are kept on the newer record (Load Latest after a conflict). infoOnly: something beside
	// the form changed (a registry check ran); unsaved edits keep the record and `modified` they started from, so a save
	// still refuses what someone else changed meanwhile instead of replacing it.
	let reads = 0
	async function fetchRecord(keepEdits = false, infoOnly = false) {
		const mine = ++reads
		const id = config.id()
		error.value = null
		try {
			const fresh = await get<R>(config.getMethod, { [config.idArg]: id })
			if (mine !== reads || id !== config.id()) return // another record, or a newer read
			if (infoOnly && dirty.value && record.value) {
				record.value = { ...fresh, modified: record.value.modified }
				return
			}
			resetDraft(fresh, keepEdits)
			record.value = fresh
		} catch (e) {
			if (mine === reads && id === config.id()) error.value = e as ApiError
		}
	}

	function resetDraft(fresh: R, keepEdits: boolean) {
		const pending = keepEdits ? changes.value : {}
		const kept = draft.value
		const editable = config.editable(fresh)
		original.value = editable ? draftOf(fresh as unknown as Record<string, unknown>, config.shape) : null
		draft.value = editable ? draftOf(fresh as unknown as Record<string, unknown>, config.shape) : null
		if (draft.value && kept)
			for (const [field, value] of Object.entries(pending)) {
				if (field in config.shape.tables) draft.value.tables[field] = kept.tables[field]
				else draft.value.fields[field] = value
			}
	}

	function startSave() {
		if (!record.value || !dirty.value) return
		if (save.value.state.step === "idle") save.value.runPreview(changes.value, record.value.modified)
	}

	async function confirmSave() {
		if (!record.value) return
		await save.value.confirm(record.value.modified)
		if (save.value.state.step === "done") {
			const title = config.title(record.value)
			await fetchRecord(false)
			save.value.reset()
			toast.success(__("Saved {0}", [title]))
		}
	}

	async function loadLatest() {
		await fetchRecord(true)
		save.value.reset()
	}

	// Leaving with unsaved changes asks first.
	function guard(to: RouteLocationNormalized) {
		if (!dirty.value) return true
		dialog.danger({
			title: __("Discard unsaved changes?"),
			message: __("Your changes to this {0} haven’t been saved. If you leave now they are lost.", [
				__(config.noun),
			]),
			confirmLabel: __("Discard Changes"),
			cancelLabel: __("Keep Editing"),
			onConfirm: () => {
				if (original.value) draft.value = JSON.parse(JSON.stringify(original.value))
				router.push(to.fullPath)
			},
		})
		return false
	}
	onBeforeRouteLeave((to) => guard(to))
	onBeforeRouteUpdate((to, from) =>
		to.params[config.routeParam] === from.params[config.routeParam] ? true : guard(to),
	)

	// ⌘S saves; the browser asks before closing with unsaved changes.
	function onKey(event: KeyboardEvent) {
		if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
			event.preventDefault()
			if (dirty.value) startSave()
		}
	}
	function onBeforeUnload(event: BeforeUnloadEvent) {
		if (dirty.value) event.preventDefault()
	}
	onMounted(() => {
		window.addEventListener("keydown", onKey)
		window.addEventListener("beforeunload", onBeforeUnload)
	})
	onBeforeUnmount(() => {
		window.removeEventListener("keydown", onKey)
		window.removeEventListener("beforeunload", onBeforeUnload)
	})

	// The open tab follows the URL (/carriers/<id>/documents); the first tab has no suffix.
	const tabFromUrl = (value?: string) => (value && config.tabs.includes(value) ? value : config.tabs[0])
	const tab = ref(tabFromUrl(config.tab()))
	watch(config.tab, (value) => (tab.value = tabFromUrl(value)))
	watch(
		tab,
		(value) => {
			const wanted = value === config.tabs[0] ? undefined : value
			if ((config.tab() || undefined) !== wanted)
				router.replace({ name: config.routeName, params: { [config.routeParam]: config.id(), tab: wanted } })
		},
		{ immediate: true },
	)
	watch(
		config.id,
		(id) => {
			save.value = createRecordSave(config.updateMethod, { [config.idArg]: id }, config.conflictCode)
			record.value = null
			fetchRecord(false)
		},
		{ immediate: true },
	)

	return {
		record,
		error,
		draft,
		dirty,
		save,
		fieldErrors,
		errorList,
		tab,
		fetchRecord,
		startSave,
		confirmSave,
		loadLatest,
	}
}
