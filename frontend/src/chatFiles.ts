// Files in Vecto AI chat (brief 0051, part 2; boards 130, 131): what the paperclip and the drop zone take, how a file
// chip reads, and the upload itself. The server checks each file again by its content when the question is sent.
import { upload } from "frappe-ui"
import { __ } from "@/translate"

/** What vecto.api.chat.status returns as `files`. */
export type FileLimits = {
	folder: string
	// Sent as the upload's fieldname: marks the file as a chat upload (the only ones the chat sends or removes).
	field: string
	types: string[]
	max_bytes: number
	max_per_message: number
	max_per_chat: number
}

/** A file sent with a question, as it shows on it (board 130). */
export type FilePart = { type: "file"; file: string; file_name: string; size: number; url?: string }

/** A file in the composer before it is sent: uploading, ready (uploaded) or refused, with the reason. */
export type Attached = {
	id: string
	file_name: string
	size: number
	state: "uploading" | "ready" | "refused"
	reason?: string
	name?: string // the uploaded File's name, sent with the question
	url?: string
	count?: number // the chip that stands for files past the limits: how many
}

export const DEFAULT_LIMITS: FileLimits = {
	folder: "Home/Vecto AI",
	field: "vecto_chat_upload",
	types: ["application/pdf", "image/png", "image/jpeg"],
	max_bytes: 20 * 1024 * 1024,
	max_per_message: 5,
	max_per_chat: 10,
}

// The picker's filter: by type and by extension, as browsers differ.
export function accept(limits: FileLimits): string {
	return [...limits.types, ".pdf", ".png", ".jpg", ".jpeg"].join(",")
}

const EXTENSIONS: Record<string, string> = {
	pdf: "application/pdf",
	png: "image/png",
	jpg: "image/jpeg",
	jpeg: "image/jpeg",
}

/** The file's type as the browser or its name gives it; the server reads the content. */
export function typeOf(file: { name: string; type?: string }): string {
	if (file.type) return file.type
	const ext = file.name.toLowerCase().split(".").pop() ?? ""
	return EXTENSIONS[ext] ?? ""
}

/** 184 KB, 1.2 MB: the size on a chip. */
export function fileSize(bytes: number): string {
	if (bytes < 1024) return __("{0} B", [bytes])
	if (bytes < 1024 * 1024) return __("{0} KB", [Math.round(bytes / 1024)])
	return __("{0} MB", [Math.round((bytes / (1024 * 1024)) * 10) / 10])
}

/** Why a file can't go with the question, or null. `alongside`: files already in the composer; `inChat`: files the
 * chat has already (10 at most a chat). */
export function refusal(
	file: { name: string; type?: string; size: number },
	limits: FileLimits,
	alongside: number,
	inChat: number,
): string | null {
	if (!limits.types.includes(typeOf(file))) return __("Only PDFs and images (PNG, JPG)")
	if (file.size > limits.max_bytes) return __("Over {0} MB", [Math.round(limits.max_bytes / (1024 * 1024))])
	if (alongside >= limits.max_per_message) return __("At most {0} files a question", [limits.max_per_message])
	if (inChat + alongside >= limits.max_per_chat)
		return __("This chat has {0} files. Start a new chat for more.", [limits.max_per_chat])
	return null
}

/** The files a chat has sent so far: they count against its 10. */
export function sentInChat(messages: { role: string; parts: { type: string }[] }[]): number {
	return messages
		.filter((m) => m.role === "user")
		.reduce((n, m) => n + m.parts.filter((p) => p.type === "file").length, 0)
}

/** Uploads one file as the person's private chat upload; resolves with its File name and URL. */
/** The name a file travels under: Frappe's upload keeps the bytes in a temporary file named after the file, shared
 * by the whole site, so two people sending `RateCon.pdf` at once could mix them. A unique prefix keeps them apart;
 * the server takes it off when the file is sent (chat_files.shown_name). */
export function travelName(name: string): string {
	const bytes = crypto.getRandomValues(new Uint8Array(5))
	return `vcu${Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("")}_${name}`
}

export async function uploadFile(file: File, limits: FileLimits): Promise<{ name: string; url: string }> {
	const sent = new File([file], travelName(file.name), { type: file.type, lastModified: file.lastModified })
	const done = await upload(sent, { private: true, folder: limits.folder, fieldname: limits.field })
	if (!done?.name) throw new Error(__("The upload didn't finish."))
	return { name: done.name, url: done.file_url }
}

/** Why a model can't take the composer's files, or null. */
export function modelRefusal(
	model: { reads_files?: boolean; own?: boolean } | undefined,
	hasFiles: boolean,
	chatHasFiles = false,
): string | null {
	if ((!hasFiles && !chatHasFiles) || !model || model.reads_files) return null
	if (model.own) return __("Your own key's models don't read files yet. Pick a model marked Reads Files.")
	return hasFiles
		? __("This model doesn't read files. Pick one marked Reads Files, or remove the files.")
		: __(
				"This chat has files, and this model doesn't read files. Pick one marked Reads Files, or start a new chat.",
			)
}

/** Whether a drag carries files (not text or a link dragged from the page). */
export function hasFiles(data: DataTransfer | null | undefined): boolean {
	return !!data && Array.from(data.types ?? []).includes("Files")
}

/** A question's files as they show on it; a link only to this site's own files. */
export function sentFiles(parts: { type: string }[]): FilePart[] {
	return (parts.filter((p) => p.type === "file") as FilePart[]).map((f) => ({
		...f,
		url: typeof f.url === "string" && /^\/(private\/)?files\//.test(f.url) ? f.url : undefined,
	}))
}
