import { watch } from "vue"
import { status } from "./socket"
import { isHidden, onVisible } from "./throttle"

// The fallback (brief 0031 decision 5): while realtime is offline, one timer for the tab ticks every Refresh Interval
// (TMS Settings) on a visible tab. When the connection comes back after having been up, everything reads once more,
// since events sent while it was down are lost.

export const DEFAULT_INTERVAL_S = 60
export const MIN_INTERVAL_S = 15

const listeners = new Set<() => void>()
let intervalMs = DEFAULT_INTERVAL_S * 1000
let timer: ReturnType<typeof setInterval> | null = null
let wasLive = false
let started = false

function tick() {
	for (const listener of [...listeners]) listener()
}

function update() {
	const want = status.value === "offline" && !isHidden() && listeners.size > 0
	if (want && !timer) timer = setInterval(tick, intervalMs)
	else if (!want && timer) {
		clearInterval(timer)
		timer = null
	}
}

function start() {
	if (started) return
	started = true
	watch(
		status,
		(now) => {
			if (now === "live") {
				if (wasLive) tick()
				wasLive = true
			}
			update()
		},
		{ flush: "sync" },
	) // every change counts, even two in one tick
	onVisible(() => {
		if (status.value === "offline") tick() // a tab coming back shows current data at once
	})
	if (typeof document !== "undefined") document.addEventListener("visibilitychange", update)
}

export function setPollInterval(seconds: number | null | undefined): void {
	intervalMs = Math.max(MIN_INTERVAL_S, seconds || DEFAULT_INTERVAL_S) * 1000
	if (timer) {
		clearInterval(timer)
		timer = null
	}
	update()
}

/** Calls back on each poll tick and once after a reconnect. Returns the stop function. */
export function onPoll(listener: () => void): () => void {
	start()
	listeners.add(listener)
	update()
	return () => {
		listeners.delete(listener)
		update()
	}
}

/** For tests. */
export function resetPoll(): void {
	listeners.clear()
	if (timer) clearInterval(timer)
	timer = null
	wasLive = false
	intervalMs = DEFAULT_INTERVAL_S * 1000
}
