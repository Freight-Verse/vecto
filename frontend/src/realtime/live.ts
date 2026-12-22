import { computed, getCurrentScope, onScopeDispose, ref, shallowRef, watch, type Ref } from "vue"
import { onPoll } from "./poll"
import { watchDoc, watchDoctype, type Change } from "./subscriptions"
import { createRefresher } from "./throttle"

// A read that keeps itself current (brief 0031): change events for the DocTypes or the record it shows, or the poll
// tick when realtime is down, go through one refresher. Components declare which modes they support (ADR-0010 §6).

export type RefreshMode = "realtime" | "poll"
export const ALL_MODES: RefreshMode[] = ["realtime", "poll"]

export type LiveOptions = {
	doctypes?: string[]
	doc?: { doctype: string; name: string } | null
	modes?: RefreshMode[]
	/** The user is working on something the refresh would disturb: hold it (decision 3). */
	busy?: () => boolean
	/** Every event, before the throttle, e.g. to tell the user's own save from someone else's. Return false to skip it. */
	filter?: (change: Change) => boolean
}

export type Live = {
	stale: Ref<boolean>
	/** Records changed since the last run, while the read waits (board 194: "4 loads updated"). */
	held: Ref<number>
	notify(): void
	flush(): void
	stop(): void
}

export function startLive(run: () => void, options: LiveOptions): Live {
	const modes = options.modes ?? ALL_MODES
	const changed = new Set<string>()
	const held = ref(0)
	const refresher = createRefresher(
		() => {
			changed.clear()
			held.value = 0
			run()
		},
		{ busy: options.busy },
	)
	const stops: (() => void)[] = [refresher.stop]
	const onChange = (change: Change) => {
		if (options.filter?.(change) === false) return
		if (change.name) {
			changed.add(`${change.doctype}\u0000${change.name}`)
			held.value = changed.size
		}
		refresher.notify()
	}
	if (modes.includes("realtime")) {
		for (const doctype of options.doctypes ?? []) stops.push(watchDoctype(doctype, onChange))
		if (options.doc) stops.push(watchDoc(options.doc.doctype, options.doc.name, onChange))
	}
	if (modes.includes("poll")) stops.push(onPoll(() => refresher.notify()))
	return {
		stale: refresher.stale,
		held,
		notify: refresher.notify,
		flush: refresher.flush,
		stop: () => stops.forEach((stop) => stop()),
	}
}

/**
 * startLive for a component: `options` is a getter, so a new record watches that record instead; it stops with the
 * component. `stale` follows the current subscription.
 */
export function useLive(run: () => void, options: () => LiveOptions | null) {
	const live = shallowRef<Live | null>(null)
	const keyOf = (o: LiveOptions | null) =>
		o && JSON.stringify([o.doctypes ?? [], o.doc ? [o.doc.doctype, o.doc.name] : null, o.modes ?? ALL_MODES])
	watch(
		() => keyOf(options()),
		() => {
			live.value?.stop()
			const o = options()
			live.value = o ? startLive(run, o) : null
		},
		{ immediate: true },
	)
	if (getCurrentScope()) onScopeDispose(() => live.value?.stop())
	return {
		stale: computed(() => live.value?.stale.value ?? false),
		held: computed(() => live.value?.held.value ?? 0),
		notify: () => live.value?.notify(),
		flush: () => live.value?.flush(),
	}
}
