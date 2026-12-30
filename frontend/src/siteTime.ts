// Frappe stores and sends datetimes without an offset, in the site's time zone (System Settings). Read them in
// that zone, so a browser in another zone shows the right moment ("10:14" in Chicago is "08:14" in Los Angeles).

const OFFSET = /(?:Z|[+-]\d{2}:?\d{2})$/i
const WALL = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2})(?::(\d{2})(?:\.(\d+))?)?)?$/
const formats = new Map<string, Intl.DateTimeFormat>()

function siteZone(): string | undefined {
	return (typeof window !== "undefined" && window.vecto_boot?.time_zone) || undefined
}

// The zone's wall clock at an instant, as if it were UTC: the difference to the instant is the zone's offset.
function wallAt(ms: number, zone: string): number {
	let format = formats.get(zone)
	if (!format) {
		format = new Intl.DateTimeFormat("en-US", {
			timeZone: zone,
			hourCycle: "h23",
			year: "numeric",
			month: "2-digit",
			day: "2-digit",
			hour: "2-digit",
			minute: "2-digit",
			second: "2-digit",
		})
		formats.set(zone, format)
	}
	const p = Object.fromEntries(format.formatToParts(new Date(ms)).map((x) => [x.type, x.value]))
	// Intl shows whole seconds: put the milliseconds back so they don't count as offset.
	return (
		Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute, +p.second) + (((ms % 1000) + 1000) % 1000)
	)
}

/** A server datetime ("2026-12-30 10:14:00") as the moment it names, read in the site's zone. A value that carries
 * its own offset is read as written; with zone null (or no site zone known), in the browser's, as written. */
export function parseServerTime(
	value: string | null | undefined,
	zone: string | null = siteZone() ?? null,
): Date | null {
	if (!value) return null
	const text = value.trim()
	const wall = WALL.exec(text)
	if (!wall || OFFSET.test(text) || !zone) {
		const date = new Date(text.replace(" ", "T"))
		return Number.isNaN(date.getTime()) ? null : date
	}
	const [, y, mo, d, h = "0", mi = "0", s = "0", frac = "0"] = wall
	// Date.UTC would roll a 13th month or a 25th hour into the next one: refuse them, as the browser's parser does.
	if (+mo < 1 || +mo > 12 || +d < 1 || +d > 31 || +h > 23 || +mi > 59 || +s > 59) return null
	const asUtc = Date.UTC(+y, +mo - 1, +d, +h, +mi, +s, Math.floor(Number(`0.${frac}`) * 1000))
	if (new Date(asUtc).getUTCDate() !== +d) return null // 31 April, 30 February
	try {
		// The zone's offsets a day and a half either side: the moment is within UTC-12 to UTC+14 of the wall clock,
		// so these lie outside any change near it (and no zone changes twice in three days). Like Python (fold=0, what
		// the server uses), a repeated hour takes its first occurrence and a skipped one the offset from before.
		const offset = (ms: number) => wallAt(ms, zone) - ms
		const before = offset(asUtc - 36 * 3600_000)
		const after = offset(asUtc + 36 * 3600_000)
		const fits = (o: number) => offset(asUtc - o) === o
		const use = fits(before) || !fits(after) ? before : after
		return new Date(asUtc - use)
	} catch {
		return new Date(asUtc + new Date(asUtc).getTimezoneOffset() * 60000) // an unknown zone name: the browser's
	}
}

/** The site's zone as a short name ("CST") when the browser is in another zone, else "": times typed in a picker
 * are the site's wall clock, and saying so keeps them apart from the browser-time stamps on other screens. */
export function siteZoneLabel(
	at: Date = new Date(),
	zone: string | null = siteZone() ?? null,
	browser: string = Intl.DateTimeFormat().resolvedOptions().timeZone,
): string {
	if (!zone) return ""
	try {
		const short = (z: string) =>
			new Intl.DateTimeFormat("en-US", { timeZone: z, timeZoneName: "short" })
				.formatToParts(at)
				.find((p) => p.type === "timeZoneName")?.value ?? z
		if (zone === browser || wallAt(at.getTime(), zone) === wallAt(at.getTime(), browser)) return ""
		return short(zone)
	} catch {
		return ""
	}
}
