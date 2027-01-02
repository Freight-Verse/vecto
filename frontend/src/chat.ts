// Vecto AI chat in the SPA (brief 0049): the shapes vecto.api.chat returns, how a streamed answer is put together
// from realtime events, and how a thread reads. No Vue here, so it is tested on its own.
import type { PreviewChange } from "@/writeFlow"
import { __ } from "@/translate"
import type { FileLimits, FilePart } from "@/chatFiles"
import type { ReportPart } from "@/modules/aiReports"

export const CHAT_EVENT = "vecto_chat"

// tag (Best, Balanced, Fast) and note come from AI Models (brief 0050); both may be empty.
// `own`: a model from the person's own key (brief 0050), shown under My Models.
export type ChatModel = {
	name: string
	title: string
	provider: string
	tag?: string
	note?: string
	own?: boolean
	// Reads Files (brief 0051): only these take files in a chat.
	reads_files?: boolean
}
// A model the person may not use: greyed in the picker, with the roles that may (board 123).
export type UnavailableModel = ChatModel & { roles: string[] }
export type ChatStatus = {
	ready: boolean
	reason: string | null
	models: ChatModel[]
	unavailable?: UnavailableModel[]
	default: string | null
	// Their role's default among company models (brief 0050): what answers when their own key fails.
	company_default?: string | null
	// Let People Choose a Model: off, everyone chats with their role's default and the picker is hidden.
	choose?: boolean
	can_manage: boolean
	max_tool_calls: number
	max_tokens: number
	tokens_today: number
	// Today's company-key tokens and the daily limit (brief 0050 part 3): own keys aren't counted.
	company_tokens_today?: number
	daily_limit?: number
	// What the paperclip takes (brief 0051).
	files?: FileLimits
}

export type TextPart = { type: "text"; text: string }
export type StepPart = { type: "step"; tool: string; ok: boolean; code: string | null }
export type PreviewPart = {
	type: "preview"
	tool: string
	method: string
	label: string
	args: Record<string, unknown>
	// record_title: the record's number or title (L-00042), added by the chat so the card says what it changes.
	preview: {
		changes: (PreviewChange & { record_title?: string })[]
		// when totals change: how much, in the record's currency
		money?: PreviewMoney | null
		notifications?: string[]
	}
	// the record the change is on, when no change names one (a new comment on a load)
	about?: { doctype: string; title: string } | null
	outcome: "confirmed" | "cancelled" | null
}
export type PreviewMoney = {
	currency: string | null
	sell_delta?: number | null
	buy_delta?: number | null
	margin_delta?: number | null
}
export type ProblemPart = { type: "problem"; code: string; message: string }
// If a Provider Fails tried the next model: says which one answered instead (brief 0050).
export type NoticePart = { type: "notice"; text: string }

/** A card's money lines: each total that changes, signed, in its currency. */
export function moneyLines(
	money: PreviewMoney | null | undefined,
	format: (v: number, currency: string | null) => string,
): { label: string; value: string }[] {
	if (!money) return []
	const rows: [string, number | null | undefined][] = [
		[__("Sell"), money.sell_delta],
		[__("Buy"), money.buy_delta],
		[__("Margin"), money.margin_delta],
	]
	return rows
		.filter(([, v]) => v != null && v !== 0)
		.map(([label, v]) => ({ label, value: `${v! > 0 ? "+" : "−"}${format(Math.abs(v!), money.currency)}` }))
}
export type Part = TextPart | StepPart | PreviewPart | ProblemPart | NoticePart | FilePart | ReportPart

export type ChatMessage = {
	name: string
	role: "user" | "assistant"
	status: "streaming" | "done" | "failed" | "stopped"
	content: string
	parts: Part[]
	error_code: string | null
	model: string | null
	time: string
	tool_calls: number
}
export type Conversation = {
	name: string
	title: string
	model: string | null
	page_context: Record<string, unknown>
	messages: ChatMessage[]
}
export type ConversationRow = {
	name: string
	title: string
	last_message_at: string | null
	model: string | null
}

/** One realtime event of an answer being written (services/chat.py, Answer._publish). */
export type ChatEvent = {
	conversation: string
	message: string
	type: "text" | "part" | "done"
	delta?: string
	part?: Part
	index?: number
	status?: ChatMessage["status"]
	error_code?: string | null
	parts?: Part[]
}

export function isChatEvent(data: unknown): data is ChatEvent {
	const d = data as Partial<ChatEvent> | null
	return (
		!!d &&
		typeof d.conversation === "string" &&
		typeof d.message === "string" &&
		(d.type === "text" || d.type === "part" || d.type === "done")
	)
}

/** Applies one event to the answer it belongs to, in place. Returns false when the answer isn't in `messages`.
 * Text arrives in pieces and joins the last text part, as the server builds it; a part lands at its index; done
 * brings the answer as saved, which settles anything a missed event left out. */
export function applyEvent(messages: ChatMessage[], event: ChatEvent): boolean | "gap" {
	const message = messages.find((m) => m.name === event.message)
	if (!message) return false
	if (event.type === "text" && event.delta) {
		message.content += event.delta
		const last = message.parts[message.parts.length - 1]
		if (last?.type === "text") last.text += event.delta
		else message.parts.push({ type: "text", text: event.delta })
	} else if (event.type === "part" && event.part) {
		const at = typeof event.index === "number" ? event.index : message.parts.length
		// A part past the end: an event was missed, so this one's place isn't known here. A card settles by its place,
		// so it waits for the answer as saved (the caller reads it) rather than landing at the wrong index.
		if (at > message.parts.length) return "gap"
		if (at < message.parts.length) message.parts[at] = event.part
		else message.parts.push(event.part)
	} else if (event.type === "done") {
		if (Array.isArray(event.parts)) {
			message.parts = event.parts
			// The saved answer's text is all its text parts: deltas missed on the way are in them.
			message.content = event.parts.map((p) => (p.type === "text" ? p.text : "")).join("")
		}
		message.status = event.status ?? "done"
		message.error_code = event.error_code ?? null
	}
	return true
}

/** How an answer's parts show: steps that follow each other form one group ("Used 2 tools"); everything else
 * stands alone. `index` is the part's place in the answer, which a preview card is settled by. */
export type Block =
	| { kind: "steps"; steps: StepPart[]; key: string }
	| { kind: "text"; text: string; key: string }
	| { kind: "preview"; part: PreviewPart; index: number; key: string }
	| { kind: "problem"; part: ProblemPart; key: string }
	| { kind: "notice"; text: string; key: string }
	// A table or chart answer (brief 0052, board 185).
	| { kind: "report"; part: ReportPart; index: number; key: string }

export function blocks(parts: Part[]): Block[] {
	const out: Block[] = []
	parts.forEach((part, index) => {
		const key = `${index}`
		if (part.type === "step") {
			const last = out[out.length - 1]
			if (last?.kind === "steps") last.steps.push(part)
			else out.push({ kind: "steps", steps: [part], key })
		} else if (part.type === "text") {
			if (part.text.trim()) out.push({ kind: "text", text: part.text, key })
		} else if (part.type === "preview") out.push({ kind: "preview", part, index, key })
		else if (part.type === "problem") out.push({ kind: "problem", part, key })
		else if (part.type === "notice") out.push({ kind: "notice", text: part.text, key })
		else if (part.type === "report") out.push({ kind: "report", part, index, key })
	})
	return out
}

/** A thread row: a message, or a note that the model changed from the previous answer's (board 124). */
export type ThreadRow =
	| { kind: "message"; message: ChatMessage; question: string | null }
	| { kind: "switched"; model: string; key: string }

/** The thread as it reads: each answer knows the question it answers (Retry asks it again), and a change of model
 * between answers shows once, before the question that used the new one. */
export function threadRows(messages: ChatMessage[], modelTitle: (name: string) => string): ThreadRow[] {
	const rows: ThreadRow[] = []
	let lastModel: string | null = null
	let question: string | null = null
	messages.forEach((message, i) => {
		if (message.role === "user") {
			question = message.content
			const answer = messages[i + 1]
			const model = answer?.role === "assistant" ? answer.model : null
			if (model && lastModel && model !== lastModel)
				rows.push({ kind: "switched", model: modelTitle(model), key: `switch-${message.name}` })
			rows.push({ kind: "message", message, question: null })
			return
		}
		if (message.model) lastModel = message.model
		rows.push({ kind: "message", message, question })
	})
	return rows
}

/** A step's outcome in a few words: done, or why it didn't run. */
export function stepOutcome(step: StepPart): string {
	if (step.ok) return __("done")
	const known: Record<string, string> = {
		NOT_PERMITTED: __("not allowed for your role"),
		UNKNOWN_TOOL: __("not a Vecto tool"),
		SECRET_NOT_ALLOWED: __("refused: secrets aren't sent"),
		NO_PREVIEW: __("can't be previewed"),
		FAILED: __("failed"),
		NOT_FOUND: __("found nothing"),
	}
	return known[step.code ?? ""] ?? (step.code ? step.code.toLowerCase().replace(/_/g, " ") : __("failed"))
}

export type ProblemView = {
	title: string
	tone: "warning" | "danger"
	/** What the person can do: ask again, or (a TMS Admin) open Settings. */
	action: "retry" | "settings" | null
}

/** How each problem shows (board 127). The server's message says what happened; this adds the title and the way on. */
export function problemView(code: string, canManage: boolean): ProblemView {
	switch (code) {
		case "KEY_FAILED":
			return {
				title: __("The model's key didn't work"),
				tone: "warning",
				action: canManage ? "settings" : null,
			}
		case "NOT_SET_UP":
			return { title: __("Vecto AI isn't set up"), tone: "warning", action: canManage ? "settings" : null }
		case "PROVIDER_BUSY":
			return { title: __("The provider is busy right now"), tone: "danger", action: "retry" }
		case "TOO_LONG":
			return { title: __("The answer reached its length limit"), tone: "warning", action: "retry" }
		case "DAILY_LIMIT":
			return { title: __("Today's company AI tokens are used up"), tone: "warning", action: null }
		case "FILE_MISSING":
			return { title: __("A file in this chat is gone"), tone: "warning", action: null }
		case "MODEL_NO_FILES":
			return { title: __("This model doesn't read files"), tone: "warning", action: null }
		case "TOO_MANY_STEPS":
			return { title: __("The answer used too many tools"), tone: "warning", action: "retry" }
		default:
			return { title: __("Vecto AI stopped answering"), tone: "danger", action: "retry" }
	}
}

/** The page the person is on, for Vecto AI: the route, a label, and the record a record page shows. */
const RECORD_PAGES: Record<string, { doctype: string; param: string }> = {
	load: { doctype: "Load Order", param: "loadRef" },
	carrier: { doctype: "Carrier", param: "carrierId" },
	customer: { doctype: "Shipper", param: "customerId" },
	facility: { doctype: "TMS Location", param: "facilityId" },
}

export function pageContext(
	route: string | null | undefined,
	params: Record<string, unknown>,
	label: string | null,
): Record<string, unknown> {
	const name = route ?? ""
	const page = RECORD_PAGES[name]
	const record = page ? params[page.param] : undefined
	return {
		route: name || null,
		label: label || null,
		...(page && typeof record === "string" && record ? { doctype: page.doctype, record } : {}),
	}
}

/** Model output as safe HTML: everything escaped first, then paragraphs, line breaks, lists, bold, italics and
 * inline code. No links, images or raw HTML: what a model writes never becomes markup it chose. */
export function renderText(text: string): string {
	const escape = (s: string) =>
		s
			.replace(/&/g, "&amp;")
			.replace(/</g, "&lt;")
			.replace(/>/g, "&gt;")
			.replace(/"/g, "&quot;")
			.replace(/'/g, "&#39;")
	const inline = (s: string) =>
		escape(s)
			.replace(/`([^`\n]+)`/g, "<code>$1</code>")
			.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>")
			.replace(/(^|[^*\w])\*([^*\n]+)\*(?!\w)/g, "$1<em>$2</em>")
	const out: string[] = []
	let list: { tag: "ul" | "ol"; items: string[] } | null = null
	let paragraph: string[] = []
	const flushParagraph = () => {
		if (paragraph.length) out.push(`<p>${paragraph.map(inline).join("<br>")}</p>`)
		paragraph = []
	}
	const flushList = () => {
		if (list)
			out.push(`<${list.tag}>${list.items.map((i) => `<li>${inline(i)}</li>`).join("")}</${list.tag}>`)
		list = null
	}
	for (const line of text.replace(/\r\n/g, "\n").split("\n")) {
		const bullet = /^\s*[-*•]\s+(.*)$/.exec(line)
		const numbered = /^\s*\d+[.)]\s+(.*)$/.exec(line)
		const heading = /^\s*#{1,6}\s+(.*)$/.exec(line)
		if (bullet || numbered) {
			flushParagraph()
			const tag = bullet ? "ul" : "ol"
			if (list && list.tag !== tag) flushList()
			if (!list) list = { tag, items: [] }
			list.items.push((bullet ?? numbered)![1])
		} else if (heading) {
			flushParagraph()
			flushList()
			out.push(`<p><strong>${inline(heading[1])}</strong></p>`)
		} else if (!line.trim()) {
			flushParagraph()
			flushList()
		} else {
			flushList()
			paragraph.push(line)
		}
	}
	flushParagraph()
	flushList()
	return out.join("")
}

/** A day in the Recent list: Today and Yesterday by the site's calendar (the server's times are its wall clock),
 * else the date as the server wrote it. */
export function recentDay(
	value: string | null,
	now: Date = new Date(),
	zone: string | null = (typeof window !== "undefined" && window.vecto_boot?.time_zone) || null,
): string {
	if (!value) return ""
	const day = value.slice(0, 10)
	const siteDay = (d: Date) => {
		try {
			return new Intl.DateTimeFormat("en-CA", {
				timeZone: zone ?? undefined,
				year: "numeric",
				month: "2-digit",
				day: "2-digit",
			}).format(d)
		} catch {
			return new Intl.DateTimeFormat("en-CA").format(d)
		}
	}
	if (day === siteDay(now)) return __("Today")
	if (day === siteDay(new Date(now.getTime() - 86_400_000))) return __("Yesterday")
	return day
}

/** A card's changes grouped by the record each one changes, in their order: the person checks the targets first. */
export function changesByRecord(changes: PreviewPart["preview"]["changes"]) {
	const groups: { key: string; record: string; changes: typeof changes }[] = []
	for (const c of changes) {
		const key = `${c.doctype}\u0000${c.name}`
		let group = groups.find((g) => g.key === key)
		if (!group) {
			// Never the ID: a record with no number shows its kind only.
			const kind = __(c.doctype ?? "")
			group = { key, record: c.record_title ? `${kind} ${c.record_title}` : kind, changes: [] }
			groups.push(group)
		}
		group.changes.push(c)
	}
	return groups
}

/** A person's chats by day for the Vecto AI page (board 21): Today, Yesterday, then Earlier; newest first within. */
export function chatGroups(
	rows: ConversationRow[],
	now: Date = new Date(),
	zone?: string | null,
): { label: string; rows: ConversationRow[] }[] {
	const groups: { label: string; rows: ConversationRow[] }[] = []
	for (const row of rows) {
		const day = recentDay(row.last_message_at, now, zone)
		const label = day === __("Today") || day === __("Yesterday") ? day : __("Earlier")
		const last = groups[groups.length - 1]
		if (last?.label === label) last.rows.push(row)
		else groups.push({ label, rows: [row] })
	}
	return groups
}

export type ToolUse = "confirm" | "read" | "failed"

/** The tools a chat used, in the order first used: Confirm for one that proposed a change, Read for one that ran and
 * answered, Failed for one whose every call was refused (a refused call doesn't say whether it reads or writes). */
export function toolsUsed(messages: ChatMessage[]): { tool: string; use: ToolUse }[] {
	const seen = new Map<string, ToolUse>()
	for (const m of messages)
		for (const p of m.parts) {
			if (p.type === "preview") seen.set(p.tool, "confirm")
			else if (p.type === "step" && seen.get(p.tool) !== "confirm")
				seen.set(p.tool, p.ok || seen.get(p.tool) === "read" ? "read" : "failed")
		}
	return [...seen].map(([tool, use]) => ({ tool, use }))
}

/** Now as the server writes times ("YYYY-MM-DD HH:MM:SS" in the site's zone), for a row updated here. */
export function siteStamp(
	now: Date = new Date(),
	zone: string | null = (typeof window !== "undefined" && window.vecto_boot?.time_zone) || null,
): string {
	const parts = (z?: string) =>
		Object.fromEntries(
			new Intl.DateTimeFormat("en-CA", {
				timeZone: z,
				year: "numeric",
				month: "2-digit",
				day: "2-digit",
				hour: "2-digit",
				minute: "2-digit",
				second: "2-digit",
				hourCycle: "h23",
			})
				.formatToParts(now)
				.map((p) => [p.type, p.value]),
		)
	let p: Record<string, string>
	try {
		p = parts(zone ?? undefined)
	} catch {
		p = parts()
	}
	return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}:${p.second}`
}

/** One row of the model picker (board 123): the model, the line under it, and whether the person may pick it. */
export type PickerRow = {
	name: string
	label: string
	tag: string
	description: string
	selected: boolean
	disabled: boolean
}

/** Titles told apart: a title two of `items` share shows the item's ID after it (a provider may give two models one
 * title, and the switch or row must say which is which). */
export function distinctTitles<T>(
	items: T[],
	title: (t: T) => string,
	id: (t: T) => string,
): (t: T) => string {
	const counts = new Map<string, number>()
	for (const t of items) counts.set(title(t), (counts.get(title(t)) ?? 0) + 1)
	return (t) => ((counts.get(title(t)) ?? 0) > 1 ? `${title(t)} (${id(t)})` : title(t))
}

/** An own model's Model ID, from its name ("own:<provider>:<model ID>"); a company model's name as it is. */
export function modelId(name: string): string {
	return name.startsWith("own:") ? name.split(":").slice(2).join(":") : name
}

/** The picker's groups: Company (the models the person's roles allow, then the active ones they may not, greyed with
 * the roles that may). My Models joins with personal keys. Empty when choosing is off or there's one model only. */
export function pickerGroups(
	status: ChatStatus | null,
	chosen: string | null,
): { group: string; note: string; rows: PickerRow[] }[] {
	if (!status?.ready || status.choose === false) return []
	const allowed = (status.models ?? []).filter((m) => !m.own)
	const mine = (status.models ?? []).filter((m) => m.own)
	const others = status.unavailable ?? []
	if (allowed.length + mine.length + others.length < 2) return []
	const line = (m: ChatModel, extra?: string) => [m.provider, m.note, extra].filter(Boolean).join(" · ")
	const companyTitle = distinctTitles(
		[...allowed, ...others],
		(m) => m.title,
		(m) => m.name,
	)
	const ownTitle = distinctTitles(
		mine,
		(m) => m.title,
		(m) => modelId(m.name),
	)
	const rows: PickerRow[] = [
		...allowed.map((m) => ({
			name: m.name,
			label: companyTitle(m),
			tag: m.tag ?? "",
			// Whether it takes files, beside the admin's own tag: the files' warnings say to pick one (brief 0051).
			description: line(m, m.reads_files ? __("Reads Files") : undefined),
			selected: m.name === chosen,
			disabled: false,
		})),
		...others.map((m) => ({
			name: m.name,
			label: companyTitle(m),
			tag: m.tag ?? "",
			description: line(m, __("{0} only", [m.roles.join(", ")])),
			selected: false,
			disabled: true,
		})),
	]
	const groups = [{ group: __("Company"), note: __("Paid by your company"), rows }]
	if (mine.length)
		groups.push({
			group: __("My Models"),
			note: __("Your key"),
			rows: mine.map((m) => ({
				name: m.name,
				label: ownTitle(m),
				tag: "",
				description: m.provider,
				selected: m.name === chosen,
				disabled: false,
			})),
		})
	return groups.filter((g) => g.rows.length)
}

/** Whether two sends carry the same files: a retry must send exactly what the first try did. */
export function sameFiles(a: unknown, b: string[]): boolean {
	const before = Array.isArray(a) ? a : []
	return before.length === b.length && before.every((x, i) => x === b[i])
}
