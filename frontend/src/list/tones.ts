// Canvas badge tones (board 01). Load Status colours (a Select users set) map onto them.
export type Tone = "neutral" | "info" | "warning" | "danger" | "success"

const COLOR_TONE: Record<string, Tone> = {
	blue: "info",
	cyan: "info",
	purple: "info",
	green: "success",
	yellow: "warning",
	orange: "warning",
	red: "danger",
	pink: "danger",
	gray: "neutral",
}

// The status dot colour per tone (canvas `.dot`).
export const TONE_DOT: Record<Tone, string> = {
	neutral: "bg-vecto-ink-muted",
	info: "bg-vecto-info",
	warning: "bg-vecto-warning",
	danger: "bg-vecto-danger",
	success: "bg-vecto-success",
}

export function statusTone(color: string | null | undefined): Tone {
	return COLOR_TONE[(color || "").toLowerCase()] ?? "neutral"
}
