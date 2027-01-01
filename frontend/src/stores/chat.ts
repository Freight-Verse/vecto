import { defineStore } from "pinia"
import { ApiError, get, post } from "@/api"
import {
	type ChatModel,
	CHAT_EVENT,
	applyEvent,
	isChatEvent,
	type ChatEvent,
	type ChatMessage,
	type ChatStatus,
	type Conversation,
	type ConversationRow,
	type PreviewPart,
	sameFiles,
} from "@/chat"
import { onConnect, onEvent, status as realtimeStatus } from "@/realtime/socket"
import { refused, type WriteResult } from "@/writeFlow"
import type { FilePart } from "@/chatFiles"
import { __ } from "@/translate"

// Vecto AI chat (brief 0049): one open chat shared by the panel and the Vecto AI page. Answers stream in over
// realtime (only to this person); without a connection the open chat is read again until the answer ends.

const key = () => globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`
const POLL_MS = 4000
// With realtime live, the open chat is still read now and then: an answer whose job died sends no "done".
const LIVE_CHECK_EVERY = 8 // polls, about 30 s

/** Where a preview card stands in this tab: busy, or the error its last try met. */
export type CardState = {
	busy: boolean
	error: string | null
	uncertain: boolean
	outcome?: PreviewPart["outcome"] // set here: kept until the server's copy says so too
	key?: string // the confirm request's key, kept for a retry after a lost answer
}

let opened = 0 // only the latest open's answer is kept: an older one would show the wrong chat
let asked = 0 // a background read that started before a new question would drop it
let recentRead = 0 // the latest Recent read wins; a rename or delete here drops one sent before it
let pollTimer: ReturnType<typeof setInterval> | null = null
let polls = 0

/**
 * A chat read while its answer is on screen. A read from just before the stream finished must not put an answer back
 * to streaming, and with realtime live an answer still streaming keeps the text received since its last save.
 */
export function reconcile(
	local: ChatMessage[],
	incoming: ChatMessage[],
	live: boolean,
	gaps: string[] = [],
): ChatMessage[] {
	const mine = new Map(local.map((m) => [m.name, m]))
	return incoming.map((m) => {
		const here = mine.get(m.name)
		if (!here || m.status !== "streaming") return m
		// Finished here (its "done" came after this read started): the finished answer stays.
		if (here.status !== "streaming") return here
		return live && !gaps.includes(m.name) ? here : m
	})
}

export const useChat = defineStore("chat", {
	state: () => ({
		status: null as ChatStatus | null,
		statusError: null as string | null,
		recent: [] as ConversationRow[],
		conversation: null as Omit<Conversation, "messages"> | null,
		messages: [] as ChatMessage[],
		loading: false,
		error: null as string | null,
		model: null as string | null,
		sending: false,
		sendError: null as string | null,
		// A question whose send got no clear answer keeps its key, so asking it again can't ask twice.
		// A question whose answer was lost: its key and exactly what was sent, so a retry is the same request.
		gaps: [] as string[], // answers that missed an event: the next read replaces them whole
		failedOpen: null as string | null, // the chat that failed to open, for Try Again
		// The last question the server took (its chat and saved title), for lists of chats to follow.
		lastSent: null as { conversation: string; count: number; started: boolean } | null,
		pending: null as { text: string; key: string; body: Record<string, unknown> } | null,
		cards: {} as Record<string, CardState>,
		// Events that came while a send was on its way: the answer's ID isn't known until it returns.
		early: [] as ChatEvent[],
		listening: false,
		// A question for the panel's box (Settings → Suggested Actions' Try in Chat): the panel takes it once.
		composerDraft: null as string | null,
	}),
	getters: {
		answering: (state) => state.messages.some((m) => m.role === "assistant" && m.status === "streaming"),
		modelTitle: (state) => (name: string | null) =>
			state.status?.models.find((m) => m.name === name)?.title ?? name ?? "",
		chosenModel(state): string | null {
			const models = state.status?.models ?? []
			// Choosing off: the default is what answers, whatever an earlier chat used.
			if (state.status?.choose === false) return state.status.default ?? null
			return models.some((m) => m.name === state.model) ? state.model : (state.status?.default ?? null)
		},
		/** Today's company tokens are used up (board 128): company models wait until midnight, own keys still answer. */
		limitReached(state): boolean {
			const s = state.status
			return !!s?.daily_limit && (s.company_tokens_today ?? 0) >= s.daily_limit
		},
		/** The model a new question goes to answers with the person's own key. */
		chosenOwn(): boolean {
			const name = this.chosenModel
			return !!this.status?.models.find((m) => m.name === name)?.own
		},
		/** The model a new question goes to, for the file checks (brief 0051). */
		chosen(): ChatModel | undefined {
			const name = this.chosenModel
			return this.status?.models?.find((m) => m.name === name)
		},
		/** The first of the person's own models, for Use My Models. */
		firstOwnModel: (state): string | null => state.status?.models.find((m) => m.own)?.name ?? null,
	},
	actions: {
		/** Listens for answers once per tab, and reads the open chat again after a reconnect. */
		start() {
			if (this.listening) return
			this.listening = true
			onEvent(CHAT_EVENT, (data) => this.receive(data))
			onConnect(() => {
				// Events sent while disconnected are gone: the answer as saved replaces what this tab has.
				if (!this.conversation || !this.answering) return
				for (const m of this.messages) if (m.status === "streaming") this.gaps.push(m.name)
				void this.reload()
			})
		},
		receive(data: unknown) {
			if (!isChatEvent(data)) return
			if (this.sending && !this.conversation) {
				this.early.push(data)
				return
			}
			// Another chat's answer (another tab, an earlier chat): not this view's.
			if (data.conversation !== this.conversation?.name) {
				if (this.sending) this.early.push(data)
				return
			}
			// An answer this tab is still asking for: its ID comes back with the send.
			const applied = applyEvent(this.messages, data)
			if (applied === "gap") {
				this.gaps.push(data.message)
				void this.reload()
				return
			}
			if (!applied) {
				if (this.sending) this.early.push(data)
				return
			}
			if (data.type === "done") {
				this.keepOutcomes()
				this.answered()
			}
		},
		/** Cards settled here keep their outcome when a read or a "done" replaces their message. */
		keepOutcomes() {
			for (const m of this.messages)
				m.parts.forEach((p, i) => {
					const outcome = this.cards[`${m.name}:${i}`]?.outcome
					if (p.type === "preview" && !p.outcome && outcome) p.outcome = outcome
				})
		},
		answered() {
			// A late "done" of an earlier answer: the one still being written keeps its watch.
			if (this.messages.some((m) => m.status === "streaming")) return
			this.stopPolling()
			void this.loadStatus(true)
			void this.loadRecent()
		},
		async loadStatus(quiet = false) {
			if (!quiet) this.statusError = null
			try {
				this.status = await get<ChatStatus>("vecto.api.chat.status")
			} catch (e) {
				if (!quiet) this.statusError = e instanceof Error ? e.message : String(e)
			}
		},
		async loadRecent() {
			const mine = ++recentRead
			try {
				const list = await get<{ items: ConversationRow[] }>("vecto.api.chat.conversations", { limit: 3 })
				if (mine === recentRead) this.recent = list.items
			} catch {
				// The welcome shows no Recent list; nothing else depends on it.
			}
		},
		/** After a chat was renamed or deleted here: Recent shows it so, and a Recent read sent before is dropped
		 * (it would bring back the old title or the deleted chat), then read again. */
		recentChanged(name: string, title: string | null) {
			const read = recentRead > 0
			recentRead++
			this.recent =
				title === null
					? this.recent.filter((r) => r.name !== name)
					: this.recent.map((r) => (r.name === name ? { ...r, title } : r))
			if (read) void this.loadRecent()
		},
		/** Back to the welcome: the next question starts a new chat. */
		/** Opens a new chat with `text` in the box, nothing sent (Try in Chat, board 126). The shell opens the panel. */
		/** Try in Chat: the chat box that shows it starts a new chat with the question in the box (takeDraft). */
		tryInChat(text: string) {
			this.composerDraft = text
		},
		newChat() {
			opened++
			this.loading = false // an open still on its way is dropped, so it can't clear this itself
			this.failedOpen = null
			this.gaps = []
			this.conversation = null
			this.model = null // a new chat starts with the person's default, not the last conversation's model
			this.messages = []
			this.error = null
			this.sendError = null
			this.pending = null
			this.cards = {}
			this.stopPolling()
		},
		async open(name: string) {
			const mine = ++opened
			this.loading = true
			this.error = null
			this.sendError = null
			this.pending = null
			this.cards = {}
			try {
				const convo = await get<Conversation>("vecto.api.chat.conversation", { name })
				if (mine !== opened) return
				this.failedOpen = null
				this.show(convo, true)
			} catch (e) {
				if (mine !== opened) return
				this.failedOpen = name
				this.error = e instanceof Error ? e.message : String(e)
			} finally {
				if (mine === opened) this.loading = false
			}
		},
		async reload() {
			if (!this.conversation) return
			const mine = opened
			const before = asked
			try {
				const convo = await get<Conversation>("vecto.api.chat.conversation", {
					name: this.conversation.name,
				})
				if (mine !== opened || before !== asked || convo.name !== this.conversation?.name) return
				const wasAnswering = this.answering
				this.show({
					...convo,
					messages: reconcile(this.messages, convo.messages, realtimeStatus.value === "live", this.gaps),
				})
				this.gaps = []
				if (wasAnswering && !this.answering) this.answered() // finished without a realtime "done"
			} catch {
				// The next poll or the realtime stream tries again.
			}
		},
		/** `opening`: the person opened this chat, so its model becomes the choice; a background read keeps theirs. */
		show(convo: Conversation, opening = false) {
			const { messages, ...rest } = convo
			this.conversation = rest
			this.messages = messages
			this.keepOutcomes()
			if (opening) {
				// The chat's own model, or else the default: never the model picked for another chat, which may be
				// the person's own key and bill them (brief 0050).
				// Before status has loaded, the chat's model is kept: chosenModel checks it once status is there.
				const usable = convo.model && (!this.status || this.status.models.some((m) => m.name === convo.model))
				this.model = usable ? convo.model : (this.status?.default ?? null)
			}
			if (this.answering) this.watchAnswer()
			else this.stopPolling()
		},
		/** Without a realtime connection, the open chat is read again until its answer ends. */
		watchAnswer() {
			if (pollTimer) return
			polls = 0
			pollTimer = setInterval(() => {
				if (!this.answering) return this.stopPolling()
				polls++
				if (realtimeStatus.value !== "live" || polls % LIVE_CHECK_EVERY === 0) void this.reload()
			}, POLL_MS)
		},
		stopPolling() {
			if (pollTimer) clearInterval(pollTimer)
			pollTimer = null
		},
		/** `pageContext`: the page the question was asked on; null keeps the chat's own (the Vecto AI page). */
		/** `files`: the uploaded files that go with it (brief 0051); they show on the question. */
		async send(text: string, pageContext: Record<string, unknown> | null, files: FilePart[] = []) {
			const question = text.trim()
			// While a chat opens, the question would go to the chat shown before it.
			// After a chat failed to open, the question would go to the chat shown before it: Try Again or New Chat first.
			if (
				!question ||
				this.sending ||
				this.loading ||
				this.failedOpen ||
				this.answering ||
				!this.status?.ready
			)
				return false
			const names = files.map((f) => f.file)
			// Only the same question with the same files is a retry: a changed one is a new request with its own key.
			const body =
				this.pending?.text === question && sameFiles(this.pending.body.files, names)
					? this.pending.body
					: {
							text: question,
							conversation: this.conversation?.name ?? null,
							model: this.chosenModel,
							page_context: pageContext,
							...(names.length ? { files: names } : {}),
							dry_run: false,
							idempotency_key: key(),
						}
			this.pending = { text: question, key: String(body.idempotency_key), body }
			this.sending = true
			this.sendError = null
			this.early = []
			const mine = opened
			try {
				const result = await post<
					WriteResult & { conversation: string; message: string; title?: string | null }
				>("vecto.api.chat.send", body)
				// Only a clear answer clears the key: anything else may have been taken, and a retry must replay it.
				if (result?.ok !== true || !result.conversation || !result.message) throw new Error("unclear answer")
				this.pending = null
				// The question's chat, also one no longer open: lists of chats follow it. Its title isn't in this
				// answer (the answer is kept for replays, which TMS Admins can read): a list reads it as its owner.
				this.lastSent = {
					conversation: result.conversation,
					count: (this.lastSent?.count ?? 0) + 1,
					started: !body.conversation, // this question started the chat
				}
				if (mine !== opened) return true // the person moved to another chat meanwhile: it's in Recent
				// A replay: the server took this question before and its events may be long gone, so read the chat.
				if (result.replayed) {
					await this.open(result.conversation)
					void this.loadRecent()
					return true
				}
				await this.afterSend(
					result.conversation,
					result.message,
					question,
					body.model as string | null,
					body.page_context as Record<string, unknown> | null,
					files,
				)
				return true
			} catch (e) {
				// The person moved to another chat meanwhile: this question's retry belongs to the chat it left.
				if (mine !== opened) return false
				if (refused(e)) this.pending = null
				// The daily limit was reached meanwhile: the banner says so (board 128), from fresh counts.
				if (refused(e) && (e as ApiError).errors.some((x) => x.code === "DAILY_LIMIT")) {
					void this.loadStatus(true)
					if (this.status)
						this.status = { ...this.status, company_tokens_today: this.status.daily_limit ?? 0 }
					return false
				}
				this.sendError = refused(e)
					? (e as ApiError).message
					: __("No clear answer came from the server. Send it again: it won't be asked twice.")
				return false
			} finally {
				this.sending = false
			}
		},
		/** `model`: the one the question was sent with (the picker may have changed since). */
		async afterSend(
			conversation: string,
			message: string,
			question: string,
			sentWith?: string | null,
			sentFrom?: Record<string, unknown> | null,
			files: FilePart[] = [],
		) {
			const model = sentWith === undefined ? this.chosenModel : sentWith
			asked++
			const now = new Date().toISOString()
			const early = this.early
			this.early = []
			if (this.conversation?.name !== conversation) {
				// A new chat: show the question and the answer being written while the chat itself is read.
				// The page it was asked on, as the server saved it (none from the Vecto AI page).
				this.conversation = { name: conversation, title: question, model, page_context: sentFrom ?? {} }
				this.messages = []
			} else if (sentFrom) {
				// A follow-up from another page: the server moved the chat's page to it ({} for a page with no
				// record); from the Vecto AI page (no page sent) it keeps the one it had.
				this.conversation.page_context = sentFrom
			}
			if (!this.messages.some((m) => m.name === message)) {
				this.messages.push(
					{
						name: `${message}-question`,
						role: "user",
						status: "done",
						content: question,
						parts: [...files],
						error_code: null,
						model: null,
						time: now,
						tool_calls: 0,
					},
					{
						name: message,
						role: "assistant",
						status: "streaming",
						content: "",
						parts: [],
						error_code: null,
						model,
						time: now,
						tool_calls: 0,
					},
				)
			}
			let done = false
			for (const event of early) {
				if (event.conversation !== conversation) continue
				const applied = applyEvent(this.messages, event)
				if (applied === "gap") this.gaps.push(event.message)
				// Only this answer's end: an earlier answer of the same chat may finish meanwhile.
				if (event.type === "done" && event.message === message && applied === true) done = true
			}
			if (done) this.answered()
			else this.watchAnswer()
			void this.loadRecent()
		},
		async stop(message: string) {
			try {
				await post("vecto.api.chat.stop", { message, dry_run: false, idempotency_key: key() })
			} catch (e) {
				this.sendError = e instanceof Error ? e.message : String(e)
			}
		},
		card(message: string, index: number): CardState {
			const id = `${message}:${index}`
			if (!this.cards[id]) this.cards[id] = { busy: false, error: null, uncertain: false }
			return this.cards[id]
		},
		/** The card's button: commits the change through its own tool with the preview's key, so a second try after a
		 * lost answer replays instead of acting twice; then records the card as confirmed. */
		/**
		 * The card's button: the server commits the change through the card's own tool and records it confirmed in one
		 * step, under the answer's lock, so a cancel from another window can't land in between. A lost answer is
		 * retried with the same key: the server replays it, and the card's tool its own key.
		 */
		async confirmCard(message: ChatMessage, index: number) {
			const part = message.parts[index] as PreviewPart | undefined
			const state = this.card(message.name, index)
			if (!part || part.type !== "preview" || part.outcome || state.busy) return
			state.busy = true
			state.error = null
			state.key ??= key()
			try {
				const done = await post<WriteResult & { outcome?: PreviewPart["outcome"] }>(
					"vecto.api.chat.confirm_preview",
					{ message: message.name, part: index, dry_run: false, idempotency_key: state.key },
				)
				// Only an explicit ok is a done change: any other answer may or may not have saved it.
				if (done?.ok !== true) throw new Error("unclear answer")
				state.uncertain = false
				this.settled(message, index, done.outcome ?? "confirmed")
			} catch (e) {
				const server =
					e instanceof ApiError ? (e.result?.outcome as PreviewPart["outcome"] | undefined) : undefined
				if (server) this.settled(message, index, server) // decided elsewhere: the server's outcome stands
				state.uncertain = !refused(e)
				state.error = state.uncertain
					? __(
							"No clear answer came from the server, so it may have been saved. Press the button again to finish it: it won't be done twice.",
						)
					: e instanceof ApiError
						? [e.message, e.errors[0]?.hint].filter(Boolean).join(" ")
						: String(e)
				if (!state.uncertain) state.key = undefined // refused: a new try is a new request
			} finally {
				state.busy = false
			}
		},
		async cancelCard(message: ChatMessage, index: number) {
			const part = message.parts[index] as PreviewPart | undefined
			const state = this.card(message.name, index)
			if (!part || part.type !== "preview" || part.outcome || state.busy) return
			state.busy = true
			state.error = null
			try {
				await this.settle(message.name, index, "cancelled")
				this.settled(message, index, "cancelled")
			} catch (e) {
				state.error = e instanceof Error ? e.message : String(e)
			} finally {
				state.busy = false
			}
		},
		/** The outcome on the card as it is now: a realtime "done" or a read may have replaced the message meanwhile. */
		settled(message: ChatMessage, index: number, outcome: PreviewPart["outcome"]) {
			const part = (this.messages.find((m) => m.name === message.name) ?? message).parts[index]
			if (part?.type === "preview") part.outcome = outcome
			this.card(message.name, index).outcome = outcome
		},
		async settle(message: string, index: number, outcome: "cancelled") {
			try {
				await post("vecto.api.chat.settle_preview", {
					message,
					part: index,
					outcome,
					dry_run: false,
					idempotency_key: key(),
				})
			} catch (e) {
				// Decided elsewhere (confirmed there, or its change committed): the card takes the server's outcome.
				const server =
					e instanceof ApiError ? (e.result?.outcome as PreviewPart["outcome"] | undefined) : undefined
				const shown = this.messages.find((m) => m.name === message)
				if (server && shown) this.settled(shown, index, server)
				throw e
			}
		},
	},
})
