import { ref, type Ref } from "vue"

// When a read refreshes (brief 0031 decision 3): at most once per REFRESH_GAP_MS, never while the tab is hidden, and
// not while the user is busy with something the refresh would disturb. Until it runs, the read is `stale`.

export const REFRESH_GAP_MS = 2000

export type Refresher = {
	/** Something the read shows changed. */
	notify(): void
	/** Run now, whatever the gap or the user is doing (the user asked). */
	flush(): void
	/** A change is waiting. */
	stale: Ref<boolean>
	stop(): void
}

export const isHidden = () => typeof document !== "undefined" && document.visibilityState === "hidden"

const visibleHooks = new Set<() => void>()
let listening = false
/** Runs each time the tab becomes visible. */
export function onVisible(hook: () => void): () => void {
	if (!listening && typeof document !== "undefined") {
		listening = true
		document.addEventListener("visibilitychange", () => {
			if (!isHidden()) for (const h of [...visibleHooks]) h()
		})
	}
	visibleHooks.add(hook)
	return () => visibleHooks.delete(hook)
}

export function createRefresher(
	run: () => void,
	options: { busy?: () => boolean; gap?: number } = {},
): Refresher {
	const gap = options.gap ?? REFRESH_GAP_MS
	const stale = ref(false)
	let timer: ReturnType<typeof setTimeout> | null = null
	let last = Number.NEGATIVE_INFINITY
	let stopped = false

	function schedule(delay?: number) {
		if (timer || stopped || !stale.value || isHidden()) return
		timer = setTimeout(fire, delay ?? Math.max(0, last + gap - Date.now()))
	}

	function fire() {
		timer = null
		if (!stale.value || isHidden()) return
		// The user is working: look again later; the read stays stale (part 2 shows that).
		if (options.busy?.()) return schedule(gap)
		flush()
	}

	function flush() {
		if (stopped) return
		if (timer) clearTimeout(timer)
		timer = null
		stale.value = false
		last = Date.now()
		run()
	}

	const stopVisible = onVisible(() => schedule())
	return {
		notify() {
			stale.value = true
			schedule()
		},
		flush,
		stale,
		stop() {
			stopped = true
			if (timer) clearTimeout(timer)
			timer = null
			stopVisible()
		},
	}
}
