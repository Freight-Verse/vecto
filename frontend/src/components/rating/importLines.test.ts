// @vitest-environment happy-dom
// Import Lines (brief 0041 part 1b, boards 237, 238): Confirm only ever commits the mode and file on screen.
import { describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"

vi.mock("frappe-ui", async () => {
	const { defineComponent: dc, h } = await import("vue")
	const Dialog = Object.assign(
		dc({
			props: { open: Boolean },
			setup:
				(p, { slots }) =>
				() =>
					p.open ? h("div", { role: "dialog" }, slots.default?.()) : null,
		}),
		{
			Title: dc({
				setup:
					(_p, { slots }) =>
					() =>
						h("h2", slots.default?.()),
			}),
		},
	)
	return {
		Dialog,
		Button: dc({
			props: { label: String, disabled: Boolean },
			emits: ["click"],
			setup:
				(p, { emit }) =>
				() =>
					h("button", { disabled: p.disabled, onClick: () => emit("click") }, p.label),
		}),
		// The uploader hands its slot nothing; the test calls the dialog's upload handler through it.
		FileUploader: dc({
			emits: ["success"],
			setup:
				(_p, { slots, emit }) =>
				() =>
					h("div", [
						h("button", {
							"data-test": "upload",
							onClick: () =>
								emit("success", { file_url: "/private/files/lines.csv", file_name: "lines.csv" }),
						}),
						slots.default?.({ openFileSelector: () => {}, uploading: false, progress: 0 }),
					]),
		}),
		TabButtons: dc({
			props: { modelValue: String, options: Array },
			emits: ["update:modelValue"],
			setup:
				(p, { emit }) =>
				() =>
					h(
						"div",
						(p.options as { value: string; label: string }[]).map((o) =>
							h(
								"button",
								{ "data-mode": o.value, onClick: () => emit("update:modelValue", o.value) },
								o.label,
							),
						),
					),
		}),
	}
})

const post = vi.fn()
vi.mock("@/api", async (orig) => {
	const real = await orig<typeof import("@/api")>()
	return { ...real, post: (...a: unknown[]) => post(...a) }
})

import ImportLinesDialog from "./ImportLinesDialog.vue"

const sheet = {
	name: "rs-1",
	rate_sheet_number: "RS-0805",
	modified: "2026-12-28 10:00:00",
	lines: [],
	others: [],
	options: { end_type: [], rate_unit: [], mode: [] },
}
const answer = (mode: string) => ({
	ok: true,
	dry_run: true,
	replayed: false,
	preview: { changes: [] },
	errors: [],
	mode,
	rows: [{ row: 2, result: "new", message: "New line" }],
	counts: { new: 1, update: 0, same: 0, error: 0 },
	columns: { origin_value: "Origin", base_rate: "Rate" },
	removed: mode === "replace" ? [{ line: 3 }] : [],
	notes: [],
})

function deferred<T>() {
	let resolve!: (v: T) => void
	const promise = new Promise<T>((r) => (resolve = r))
	return { promise, resolve }
}

describe("ImportLinesDialog", () => {
	it("never commits a Replace preview after the user switched back to Add and Update", async () => {
		post.mockReset()
		const replacing = deferred<unknown>()
		post.mockImplementation((_m: string, args: { mode: string; dry_run: boolean }) =>
			args.mode === "replace" && args.dry_run ? replacing.promise : Promise.resolve(answer(args.mode)),
		)
		const w = mount(ImportLinesDialog, {
			props: { sheet: sheet as never, open: true },
			attachTo: document.body,
		})
		await w.find("[data-test=upload]").trigger("click")
		await flushPromises()
		await w.find("[data-mode=replace]").trigger("click") // the Replace preview starts and hangs
		await flushPromises()
		await w.find("[data-mode=add]").trigger("click") // back to Add while it's loading
		await flushPromises()
		replacing.resolve(answer("replace")) // the stale Replace answer lands
		await flushPromises()

		const previews = post.mock.calls.filter((c) => c[1].dry_run).map((c) => c[1].mode)
		expect(previews).toEqual(["add", "replace", "add"]) // the Add preview runs again
		const confirm = w.findAll("button").find((b) => b.text().startsWith("Import"))!
		expect(confirm.attributes("disabled")).toBeUndefined()
		await confirm.trigger("click")
		await flushPromises()
		const commits = post.mock.calls.filter((c) => !c[1].dry_run)
		expect(commits).toHaveLength(1)
		expect(commits[0][1].mode).toBe("add")
		w.unmount()
	})

	it("shows the columns it matched, and drops the last file's rows when the next preview is refused", async () => {
		post.mockReset()
		post.mockResolvedValueOnce(answer("add")).mockResolvedValueOnce({
			ok: false,
			dry_run: true,
			replayed: false,
			preview: null,
			errors: [{ code: "FILE_UNREADABLE", message: "The file couldn't be read.", hint: null, field: null }],
		})
		const w = mount(ImportLinesDialog, {
			props: { sheet: sheet as never, open: true },
			attachTo: document.body,
		})
		await w.find("[data-test=upload]").trigger("click")
		await flushPromises()
		expect(w.text()).toContain("Origin")
		expect(w.text()).toContain("New line")
		await w.find("[data-mode=replace]").trigger("click")
		await flushPromises()
		expect(w.text()).not.toContain("New line")
		w.unmount()
	})
})
