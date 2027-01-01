// How Vecto AI's questions name the page the person is on (brief 0049). The questions themselves are suggested
// actions (brief 0051, `aiActions.ts`), which TMS Admins edit in Settings.
import { __ } from "@/translate"

const RECORD_NOUN: Record<string, string> = {
	load: __("load {0}"),
	carrier: __("carrier {0}"),
	customer: __("customer {0}"),
	facility: __("facility {0}"),
}

/** How a prompt names the open record: a load by its number; others by title and ID, or the ID alone. */
export function recordSubject(route: string, id: string, title?: string | null): string {
	const named = route === "load" || !title || title === id ? id : `${title} (ID ${id})`
	// A callback keeps the name literal: "$&" in a title is text, not a replacement pattern.
	return (RECORD_NOUN[route] ?? "{0}").replace("{0}", () => named)
}

/** The page the prompts are for: a Space URL (/s/vecto/p/carriers) resolves to its page, whose id matches the
 * route name of its old address (carriers), so both addresses get the same prompts. */
export function promptPage(
	route: string | null | undefined,
	params: Record<string, unknown>,
	pages: { id: string; slug: string }[] = [],
): string | null {
	if (route !== "space-page") return route ?? null
	return pages.find((p) => p.slug === params.pageSlug)?.id ?? null
}
