import { ref } from "vue"
import { io } from "socket.io-client"

// One connection per tab to Frappe's realtime server (brief 0031 decision 1). Nothing here knows about screens: the
// rest of the realtime service listens through onEvent and onConnect.

export type RealtimeStatus = "connecting" | "live" | "offline"
/** Without a connection for this long, the tab counts as offline and screens poll instead. */
export const OFFLINE_AFTER_MS = 10_000

/** The part of a socket.io client the service uses; tests pass a fake. */
export type SocketLike = {
	on(event: string, callback: (...args: never[]) => void): unknown
	emit(event: string, ...args: unknown[]): unknown
	disconnect(): unknown
}
type Listener = (data: unknown) => void

export const status = ref<RealtimeStatus>("offline")

let socket: SocketLike | null = null
let offlineTimer: ReturnType<typeof setTimeout> | null = null
const listeners = new Map<string, Set<Listener>>()
const connectHooks = new Set<() => void>()

/** Desk's rule: the site's origin, or on a dev server the realtime port on the same host; the namespace is the site. */
export function realtimeUrl(
	location: { protocol: string; hostname: string; origin: string },
	site: string,
	port?: number | null,
): string {
	const base = port ? `${location.protocol}//${location.hostname}:${port}` : location.origin
	return `${base}/${site}`
}

function armOffline() {
	if (offlineTimer) return
	offlineTimer = setTimeout(() => {
		offlineTimer = null
		status.value = "offline"
	}, OFFLINE_AFTER_MS)
}

function attach(event: string) {
	socket?.on(event, (data: unknown) => {
		for (const listener of [...(listeners.get(event) ?? [])]) listener(data)
	})
}

/** Opens the connection once. The session cookie authenticates it; socket.io reconnects on its own. */
export function connect(create: () => SocketLike): void {
	if (socket) return
	socket = create()
	status.value = "connecting"
	armOffline()
	socket.on("connect", () => {
		if (offlineTimer) clearTimeout(offlineTimer)
		offlineTimer = null
		status.value = "live"
		for (const hook of [...connectHooks]) hook()
	})
	socket.on("disconnect", () => {
		if (status.value === "live") status.value = "connecting"
		armOffline()
	})
	for (const event of listeners.keys()) attach(event)
}

/** The app's connection, from the boot data (main.ts). */
export function startRealtime(
	boot: { site_name?: string; socketio_port?: number | null } | null | undefined,
) {
	const site = boot?.site_name || window.location.hostname
	connect(
		() =>
			io(realtimeUrl(window.location, site, boot?.socketio_port), {
				withCredentials: true,
			}) as unknown as SocketLike,
	)
}

export function onEvent(event: string, listener: Listener): () => void {
	let set = listeners.get(event)
	if (!set) {
		set = new Set()
		listeners.set(event, set)
		attach(event)
	}
	set.add(listener)
	return () => set.delete(listener)
}

/** Runs on every (re)connection, e.g. to join rooms again. */
export function onConnect(hook: () => void): () => void {
	connectHooks.add(hook)
	return () => connectHooks.delete(hook)
}

/** Sends to the server; socket.io buffers it until connected. Nothing happens without a connection. */
export function emit(event: string, ...args: unknown[]): void {
	socket?.emit(event, ...args)
}

/** For tests: forget the connection and everything listening. */
export function resetRealtime(): void {
	socket?.disconnect()
	socket = null
	if (offlineTimer) clearTimeout(offlineTimer)
	offlineTimer = null
	status.value = "offline"
	listeners.clear()
	connectHooks.clear()
}
