import { describe, expect, it, vi } from "vitest"

// Frappe UI's source doesn't load under Vitest: only its upload is used here.
vi.mock("frappe-ui", () => ({ upload: vi.fn() }))
import {
	DEFAULT_LIMITS,
	fileSize,
	hasFiles,
	modelRefusal,
	refusal,
	sentFiles,
	sentInChat,
	typeOf,
} from "@/chatFiles"

const pdf = (size = 1000) => ({ name: "RateCon.pdf", type: "application/pdf", size })

describe("what the chat takes (brief 0051)", () => {
	it("takes PDFs and images up to 20 MB, five a question and ten a chat", () => {
		expect(refusal(pdf(), DEFAULT_LIMITS, 0, 0)).toBeNull()
		expect(refusal({ name: "pod.jpg", type: "image/jpeg", size: 10 }, DEFAULT_LIMITS, 0, 0)).toBeNull()
		expect(refusal({ name: "a.docx", type: "application/msword", size: 10 }, DEFAULT_LIMITS, 0, 0)).toMatch(
			/PDFs and images/,
		)
		expect(refusal({ name: "a.gif", type: "image/gif", size: 10 }, DEFAULT_LIMITS, 0, 0)).toMatch(/PDFs/)
		expect(refusal(pdf(20 * 1024 * 1024 + 1), DEFAULT_LIMITS, 0, 0)).toBe("Over 20 MB")
		expect(refusal(pdf(), DEFAULT_LIMITS, 5, 0)).toMatch(/At most 5/)
		expect(refusal(pdf(), DEFAULT_LIMITS, 2, 8)).toMatch(/new chat/)
		expect(refusal(pdf(), DEFAULT_LIMITS, 1, 8)).toBeNull()
	})

	it("reads the type from the name when the browser gives none", () => {
		expect(typeOf({ name: "Scan.JPEG" })).toBe("image/jpeg")
		expect(typeOf({ name: "notes" })).toBe("")
	})

	it("says sizes the way the chip shows them", () => {
		expect(fileSize(512)).toBe("512 B")
		expect(fileSize(184 * 1024)).toBe("184 KB")
		expect(fileSize(1.2 * 1024 * 1024)).toBe("1.2 MB")
	})

	it("counts the files a chat has sent", () => {
		const messages = [
			{ role: "user", parts: [{ type: "file" }, { type: "file" }] },
			{ role: "assistant", parts: [{ type: "text" }] },
			{ role: "user", parts: [{ type: "file" }] },
		]
		expect(sentInChat(messages)).toBe(3)
	})

	it("refuses files for a model that doesn't read them, and says why for an own key", () => {
		expect(modelRefusal({ reads_files: true }, true)).toBeNull()
		expect(modelRefusal({ reads_files: false }, false)).toBeNull()
		expect(modelRefusal({}, true)).toMatch(/doesn't read files/)
		expect(modelRefusal({ own: true }, true)).toMatch(/own key/)
	})

	it("links a sent file only to this site's files", () => {
		const shown = sentFiles([
			{ type: "text" },
			{ type: "file", file: "f1", file_name: "a.pdf", size: 1, url: "/private/files/a.pdf" },
			{ type: "file", file: "f2", file_name: "b.pdf", size: 1, url: "javascript:alert(1)" },
		] as never)
		expect(shown.map((f) => f.url)).toEqual(["/private/files/a.pdf", undefined])
	})

	it("takes a drag only when it carries files", () => {
		expect(hasFiles({ types: ["Files"] } as never)).toBe(true)
		expect(hasFiles({ types: ["text/plain"] } as never)).toBe(false)
		expect(hasFiles(null)).toBe(false)
	})
})
