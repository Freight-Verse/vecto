// Vecto AI suggested actions (brief 0051, boards 122 and 126): the chat's ready questions and changes for a page,
// set up by TMS Admins in Settings → Suggested Actions. The server picks which show (page, roles, Only When); the
// browser fills {record}, {view} and {customer} from the page.
import { nextTick, ref, watch, type Ref } from "vue"
import { get } from "@/api"
import { useLive } from "@/realtime"
import { recordSubject } from "@/assistant"
import { __ } from "@/translate"

export type ActionKind = "Ask" | "Change"
export type ActionSend = "Send" | "Fill In"

export type SuggestedAction = {
	name: string
	label: string
	prompt: string
	kind: ActionKind
	send: ActionSend
}

/** An action with its question filled in for the page. */
export type FilledAction = SuggestedAction & { text: string }

export type ActionPage = {
	/** The page id the actions are for (a route name: loads, load, carriers…). */
	page: string | null
	/** The open record on a record page: a load's number, a carrier's ID… */
	record: string | null
	/** The record's title, or the page's label when no record is open. */
	label: string | null
}

/** The page of a chat's saved context (`chat.pageContext`): the page it was asked on. */
export function actionPageOf(context: Record<string, unknown> | null | undefined): ActionPage {
	const text = (v: unknown) => (typeof v === "string" && v ? v : null)
	return { page: text(context?.route), record: text(context?.record), label: text(context?.label) }
}

/** The question with {record}, {view} and {customer} filled in. The server only sends actions the page can fill. */
export function fillPrompt(prompt: string, where: ActionPage, viewLabel?: string | null): string {
	const page = where.page ?? ""
	const record = where.record ? recordSubject(page, where.record, where.label) : ""
	const customer =
		page === "customer" ? record : page === "load" && record ? __("the customer of {0}", [record]) : ""
	const view = viewLabel ?? (where.record ? "" : where.label) ?? ""
	const values: Record<string, string> = { record, customer, view: view || __("this view") }
	// One pass over the question as written: a name that holds "{customer}" or "$&" stays literal text.
	return prompt.replace(/\{\s*(record|customer|view)\s*\}/g, (_m, key: string) => values[key])
}

export function fillActions(actions: SuggestedAction[], where: ActionPage, viewLabel?: string | null) {
	return actions.map((a) => ({ ...a, text: fillPrompt(a.prompt, where, viewLabel) }))
}

/** The actions for the page in `where`, reloaded when it changes. A reply for a page no longer shown is dropped. */
export function useSuggestedActions(where: Ref<ActionPage>, enabled: Ref<boolean>) {
	const actions = ref<SuggestedAction[]>([])
	const canManage = ref(false)
	// The open load, when an action depends on its status (Only When): its changes ask again.
	const load_ = ref<string | null>(null)
	// The page's name for {view}, from the server: a record page knows only its record's title.
	const view = ref<string | null>(null)
	let ticket = 0
	async function load() {
		const mine = ++ticket
		if (!enabled.value) {
			actions.value = []
			return
		}
		const { page, record } = where.value
		try {
			const out = await get<{
				actions: SuggestedAction[]
				can_manage: boolean
				load?: string | null
				view?: string | null
			}>("vecto.api.ai_actions.for_page", { page: page ?? "home", ...(record ? { record } : {}) })
			if (mine !== ticket) return
			actions.value = out.actions
			canManage.value = out.can_manage
			load_.value = out.load ?? null
			view.value = out.view ?? null
		} catch {
			// Suggestions are a help, not the chat: without them the chat still works.
			if (mine === ticket) actions.value = []
		}
	}
	// One string, so a chat refresh that rebuilds `where` with the same page, record and state asks nothing again.
	watch(
		() => `${where.value.page ?? ""}|${where.value.record ?? ""}|${enabled.value}`,
		() => {
			actions.value = [] // never show the last page's actions on this one
			load_.value = null
			view.value = null
			void load()
		},
		{ immediate: true },
	)
	// A status change (here or by someone else) changes which Only When actions apply.
	useLive(
		() => void load(),
		() => (load_.value ? { doc: { doctype: "Load Order", name: load_.value } } : null),
	)
	return { actions, canManage, load, view }
}

/** The chat box a Try in Chat question can go in. */
export type DraftBox = { text: () => string; fill: (value: string) => void }

/** Puts a Try in Chat question (`chat.composerDraft`) in a new chat's box. A question already typed in the box is
 * never replaced: it stays, and the person is told to send or clear it first. */
export async function takeDraft(
	chat: { composerDraft: string | null; newChat: () => void },
	box: DraftBox,
	warn: (message: string) => void,
) {
	const text = chat.composerDraft
	if (text === null) return
	chat.composerDraft = null
	const typed = box.text().trim()
	if (typed && typed !== text.trim()) {
		warn(__("Send or clear the question in the chat box first, then Try in Chat again."))
		return
	}
	chat.newChat()
	await nextTick() // the box empties on the switch to a new chat; the question goes in after
	box.fill(text)
}
