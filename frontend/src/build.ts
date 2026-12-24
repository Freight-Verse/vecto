// Block states (brief 0039, boards 213, 213b): is a newer SPA deployed than the one this page runs? The build is the
// content hash in the entry file's name; the server reads it from the page it serves (vecto.api.ui.build).
import { computed, reactive } from "vue"
import { get } from "@/api"
import { onConnect } from "@/realtime/socket"

const ENTRY = /\/index-([A-Za-z0-9_-]+)\.js(?:$|\?)/

/** This page's build, from its entry script; null under `yarn dev`, which has no hashed entry. */
export function ownBuild(doc: Document = document): string | null {
	for (const s of Array.from(doc.querySelectorAll<HTMLScriptElement>("script[src]"))) {
		const m = ENTRY.exec(s.getAttribute("src") || "")
		if (m) return m[1]
	}
	return null
}

/** A newer build is deployed: both known and different. */
export function isStale(own: string | null, server: string | null | undefined): boolean {
	return !!own && !!server && own !== server
}

export const buildState = reactive({ own: null as string | null, stale: false })
// Blocks showing "Vecto was updated"; with two or more, one bar replaces their boxes (213b).
const updated = reactive(new Set<string>())
export function markUpdated(instance: string, on: boolean) {
	if (on) updated.add(instance)
	else updated.delete(instance)
}
export const showUpdateBar = computed(() => buildState.stale || updated.size >= 2)

export function noteServerBuild(server: string | null | undefined) {
	if (isStale(buildState.own, server)) buildState.stale = true
}

async function check() {
	try {
		noteServerBuild((await get<{ build: string | null }>("vecto.api.ui.build")).build)
	} catch {
		// Offline or the server is restarting: the next check tells.
	}
}

const EVERY = 5 * 60 * 1000
let started = false
/** Starts the checks once: on boot, when the tab comes back, after a realtime reconnect and every five minutes. */
export function startBuildCheck(serverBuild: string | null | undefined) {
	if (started) return
	started = true
	buildState.own = ownBuild()
	noteServerBuild(serverBuild)
	if (!buildState.own) return
	document.addEventListener("visibilitychange", () => {
		if (document.visibilityState === "visible") void check()
	})
	onConnect(() => void check())
	setInterval(() => void check(), EVERY)
}

export function reloadPage() {
	window.location.reload()
}
