import { describe, expect, it } from "vitest"
import { createPageContext, type RecordRef } from "./context"
import type { BlockBinding, SpaceBlock } from "@/types"

const block = (instance: string, record?: BlockBinding, takes = ["Load Order"]): SpaceBlock => ({
	instance,
	component: "vecto.x",
	version: "^1.0",
	layout: { x: 0, y: 0, w: 6 },
	config: {},
	bindings: record ? { record } : {},
	takes,
	state: "ok",
	message: null,
	title: `Title ${instance}`,
	app: "vecto",
	component_version: "1.0.0",
})
const load = (name: string): RecordRef => ({ doctype: "Load Order", name, title: name })

describe("page context", () => {
	const list = block("list")
	const bound = block("bound", { from: "block", instance: "list" })
	const context = createPageContext(() => [list, bound])

	it("gives a bound block the record published by its source: publish, replace, clear", () => {
		expect(context.resolve(bound)).toBeNull()
		context.publish("list", load("L-1"))
		expect(context.resolve(bound)).toEqual(load("L-1"))
		context.publish("list", load("L-2"))
		expect(context.resolve(bound)?.name).toBe("L-2")
		context.publish("list", null)
		expect(context.resolve(bound)).toBeNull()
		expect(context.sourceTitle(bound)).toBe("Title list")
	})

	it("passes only types the block takes, and nothing to an unbound block", () => {
		context.publish("list", { doctype: "Carrier", name: "C-1", title: null })
		expect(context.resolve(bound)).toBeNull()
		context.publish("list", load("L-1"))
		expect(context.resolve(list)).toBeNull()
	})

	it("knows when another block that works follows a block", () => {
		expect(context.followed("list")).toBe(true)
		expect(context.followed("bound")).toBe(false)
		const denied = { ...bound, state: "no_access" as const }
		expect(createPageContext(() => [list, denied]).followed("list")).toBe(false)
	})

	it("resolves a fixed record; a route has none yet", () => {
		const fixed = block("f", { from: "record", doctype: "Load Order", name: "L-9" })
		expect(context.resolve(fixed)).toEqual({ doctype: "Load Order", name: "L-9", title: null })
		expect(context.resolve(block("r", { from: "route" }))).toBeNull()
	})
})
