import {
	computed,
	inject,
	onScopeDispose,
	provide,
	shallowReactive,
	watch,
	type ComputedRef,
	type InjectionKey,
} from "vue"
import type { SpaceBlock } from "@/types"

// Context between the blocks of one page (ADR-0010 §6, brief 0024). A block publishes the record selected in it; a
// block bound to it gets that record as a prop. Context only names a record: the receiving component reads it through
// the permission-checked tools, so it never grants access.
export type RecordRef = { doctype: string; name: string; title: string | null }
/** What a bound component receives from BlockHost: the record (null until one is selected) and the block giving it. */
export type ContextProps = { record: RecordRef | null; contextSource: string | null }

export type PageContext = {
	publish(instance: string, record: RecordRef | null): void
	/** The block's record by its binding, or null: nothing selected, or a type the block doesn't take. */
	resolve(block: SpaceBlock): RecordRef | null
	/** The title of the block it follows, for "Pick a load in Loads". */
	sourceTitle(block: SpaceBlock): string | null
	/** Another block shows the record selected in this one. A block that can't show anything doesn't count. */
	followed(instance: string): boolean
	/** A block shows a placeholder instead of its component (a failure or "No Access" while running), or no longer. */
	setBroken(instance: string, broken: boolean): void
}

const PAGE: InjectionKey<PageContext> = Symbol("vecto page context")
const BLOCK: InjectionKey<() => string> = Symbol("vecto block instance")

export function createPageContext(blocks: () => SpaceBlock[]): PageContext {
	const selected = shallowReactive(new Map<string, RecordRef>())
	const broken = shallowReactive(new Set<string>())
	const sourceOf = (block: SpaceBlock) => {
		const binding = block.bindings?.record
		return binding?.from === "block" ? binding.instance : null
	}
	return {
		publish(instance, record) {
			if (record) selected.set(instance, record)
			else selected.delete(instance)
		},
		resolve(block) {
			const binding = block.bindings?.record
			let record: RecordRef | null = null
			if (binding?.from === "block") record = selected.get(binding.instance) ?? null
			else if (binding?.from === "record")
				record = { doctype: binding.doctype, name: binding.name, title: null }
			// "route": no Space page carries a record in its URL yet.
			return record && block.takes?.includes(record.doctype) ? record : null
		},
		sourceTitle(block) {
			const instance = sourceOf(block)
			return blocks().find((b) => b.instance === instance)?.title ?? null
		},
		followed(instance) {
			return blocks().some((b) => b.state === "ok" && !broken.has(b.instance) && sourceOf(b) === instance)
		},
		setBroken(instance, value) {
			if (value) broken.add(instance)
			else broken.delete(instance)
		},
	}
}

/** One context per page: SpacePage provides it to its blocks. */
export function providePageContext(blocks: () => SpaceBlock[]): PageContext {
	const context = createPageContext(blocks)
	provide(PAGE, context)
	return context
}

/** For BlockHost: tells the components inside which block they are, and gives the block's context props. */
export function useBlockContext(block: () => SpaceBlock): ComputedRef<ContextProps | null> {
	provide(BLOCK, () => block().instance)
	const page = inject(PAGE, null)
	return computed(() =>
		block().bindings?.record
			? { record: page?.resolve(block()) ?? null, contextSource: page?.sourceTitle(block()) ?? null }
			: null,
	)
}

/** For BlockHost: tells the page whether the block shows a placeholder, so a list it follows keeps its own preview. */
export function useReportBroken(instance: string, broken: () => boolean): void {
	const page = inject(PAGE, null)
	if (!page) return
	watch(broken, (value) => page.setBroken(instance, value), { immediate: true })
	onScopeDispose(() => page.setBroken(instance, false))
}

/**
 * For a component whose manifest `gives` records: publish the selected one. Does nothing outside a page. `followed`:
 * another block already shows that record, so the component hides its own preview of it.
 */
export function usePublishRecord(record: () => RecordRef | null): { followed: ComputedRef<boolean> } {
	const page = inject(PAGE, null)
	const instance = inject(BLOCK, null)
	if (!page || !instance) return { followed: computed(() => false) }
	const id = instance()
	watch(record, (value) => page.publish(id, value), { immediate: true })
	onScopeDispose(() => page.publish(id, null))
	return { followed: computed(() => page.followed(id)) }
}
