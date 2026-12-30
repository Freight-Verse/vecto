import { __ } from "@/translate"
// One door to the server. Reads are GET (Vecto read tools are whitelisted for GET only), writes are POST.
// Errors come back as ApiError with Vecto's {code, message, hint} shape (docs/MCP_AND_CHAT.md rule 8).

export type VectoError = { code: string; message: string; hint?: string | null }

export class ApiError extends Error {
	errors: VectoError[]
	// A write tool's whole answer when it said ok: false; a batch's preview still says why each item was skipped.
	result?: Record<string, unknown>
	// The HTTP status when the server (or a proxy in front of it) answered with an error.
	status?: number
	constructor(errors: VectoError[], result?: Record<string, unknown>, status?: number) {
		super(errors[0]?.message || __("Request failed"))
		this.errors = errors
		this.result = result
		this.status = status
	}
}

type Args = Record<string, unknown>

export function get<T>(method: string, args: Args = {}, signal?: AbortSignal): Promise<T> {
	const query = new URLSearchParams()
	for (const [key, value] of Object.entries(args)) {
		if (value === undefined || value === null || value === "") continue
		query.set(key, typeof value === "string" ? value : JSON.stringify(value))
	}
	// Marks calls from Vecto's own screens in the audit (source "app"); a label only, never a permission.
	return send<T>(`/api/method/${method}?${query}`, {
		method: "GET",
		headers: { "X-Vecto-Source": "app" },
		...(signal && { signal }),
	})
}

export function post<T>(method: string, args: Args = {}): Promise<T> {
	return send<T>(`/api/method/${method}`, {
		method: "POST",
		headers: {
			"Content-Type": "application/json",
			"X-Frappe-CSRF-Token": window.csrf_token || "",
			"X-Vecto-Source": "app",
		},
		body: JSON.stringify(args),
	})
}

const UNREADABLE = Symbol("unreadable")

async function send<T>(url: string, init: RequestInit): Promise<T> {
	const response = await fetch(url, { ...init, headers: { Accept: "application/json", ...init.headers } })
	const data = await response.json().catch(() => (response.ok ? UNREADABLE : {}))
	// A success that isn't JSON (a login page, a cut-off body) is no answer: the caller can't tell what happened.
	if (data === UNREADABLE) throw new Error(`Unreadable answer from the server (HTTP ${response.status})`)
	if (!response.ok) throw new ApiError(parseFrappeError(data, response.status), undefined, response.status)
	const message = (data as { message?: unknown }).message
	if (isFailure(message)) throw new ApiError(message.errors, message as Record<string, unknown>)
	return message as T
}

function isFailure(value: unknown): value is { ok: false; errors: VectoError[] } {
	return (
		typeof value === "object" &&
		value !== null &&
		(value as { ok?: unknown }).ok === false &&
		Array.isArray((value as { errors?: unknown }).errors)
	)
}

/** Turn a Frappe error response into Vecto errors. Read tools raise "CODE: message (hint)". */
export function parseFrappeError(data: Record<string, unknown>, status: number): VectoError[] {
	let text = ""
	try {
		const messages = JSON.parse(String(data._server_messages || "[]")) as string[]
		text = messages.map((m) => JSON.parse(m).message as string).join(" ")
	} catch {
		text = ""
	}
	if (!text && typeof data.exception === "string") text = data.exception.split(": ").slice(1).join(": ")
	if (!text) text = status === 403 ? __("You don't have permission to do this.") : __("Something went wrong.")
	text = text.replace(/<[^>]+>/g, "").trim()
	const coded = text.match(/^([A-Z][A-Z_]+): (.*?)(?: \((.*)\))?$/)
	if (coded) return [{ code: coded[1], message: coded[2], hint: coded[3] ?? null }]
	const type = typeof data.exc_type === "string" ? data.exc_type : `HTTP_${status}`
	return [{ code: type, message: text, hint: null }]
}
