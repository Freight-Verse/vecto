import { emit, onConnect, onEvent } from "./socket"

// Frappe's own change events (brief 0031 decision 2): list_update to a DocType's room, doc_update and docinfo_update
// (a comment) to a record's room. Joining a room checks read permission on the server, so a user only hears about
// what they may read. Rooms are shared: the first watcher joins, the last one leaves, and a reconnect joins again.

export type Change = {
	event: "list_update" | "doc_update" | "docinfo_update"
	doctype: string
	name: string
	user?: string // list_update only: who saved
	modified?: string // doc_update only
}
type Callback = (change: Change) => void
type Payload = Record<string, unknown> | null | undefined

const doctypeRooms = new Map<string, Set<Callback>>()
const docRooms = new Map<string, Set<Callback>>()
const docKey = (doctype: string, name: string) => JSON.stringify([doctype, name])
let wired = false

function fire(set: Set<Callback> | undefined, change: Change) {
	for (const callback of [...(set ?? [])]) callback(change)
}

function wire() {
	if (wired) return
	wired = true
	onEvent("list_update", (data) => {
		const d = data as Payload
		if (!d?.doctype) return
		fire(doctypeRooms.get(String(d.doctype)), {
			event: "list_update",
			doctype: String(d.doctype),
			name: String(d.name ?? ""),
			user: d.user ? String(d.user) : undefined,
		})
	})
	onEvent("doc_update", (data) => {
		const d = data as Payload
		if (!d?.doctype || !d.name) return
		fire(docRooms.get(docKey(String(d.doctype), String(d.name))), {
			event: "doc_update",
			doctype: String(d.doctype),
			name: String(d.name),
			modified: d.modified ? String(d.modified) : undefined,
		})
	})
	onEvent("docinfo_update", (data) => {
		const doc = (data as Payload)?.doc as Payload
		if (!doc?.reference_doctype || !doc.reference_name) return
		const doctype = String(doc.reference_doctype)
		const name = String(doc.reference_name)
		fire(docRooms.get(docKey(doctype, name)), { event: "docinfo_update", doctype, name })
	})
	onConnect(() => {
		for (const doctype of doctypeRooms.keys()) emit("doctype_subscribe", doctype)
		for (const key of docRooms.keys()) emit("doc_subscribe", ...(JSON.parse(key) as [string, string]))
	})
}

/** Calls back on every saved change to a record of the DocType. Returns the stop function. */
export function watchDoctype(doctype: string, callback: Callback): () => void {
	wire()
	let set = doctypeRooms.get(doctype)
	if (!set) {
		set = new Set()
		doctypeRooms.set(doctype, set)
		emit("doctype_subscribe", doctype)
	}
	set.add(callback)
	return () => {
		set.delete(callback)
		if (set.size || doctypeRooms.get(doctype) !== set) return
		doctypeRooms.delete(doctype)
		emit("doctype_unsubscribe", doctype)
	}
}

/** Calls back on every saved change and comment on one record. Returns the stop function. */
export function watchDoc(doctype: string, name: string, callback: Callback): () => void {
	wire()
	const key = docKey(doctype, name)
	let set = docRooms.get(key)
	if (!set) {
		set = new Set()
		docRooms.set(key, set)
		emit("doc_subscribe", doctype, name)
	}
	set.add(callback)
	return () => {
		set.delete(callback)
		if (set.size || docRooms.get(key) !== set) return
		docRooms.delete(key)
		emit("doc_unsubscribe", doctype, name)
	}
}

/** For tests. */
export function resetSubscriptions(): void {
	doctypeRooms.clear()
	docRooms.clear()
	wired = false
}
