// The assistant panel until chat ships: sample prompts for the page, and how to reach Vecto from an AI client today
// through Frappe's MCP server (ADR-0007, docs/CONNECT_AI_CLIENT.md).
import { __ } from "@/translate"

/** Each page's prompts; they ask only for what Vecto's tools already do. */
const PROMPTS: Record<string, string[]> = {
	home: [
		__("Which loads picking up today still have no carrier?"),
		__("Show loads in transit and when they deliver."),
		__("Which loads need attention right now?"),
	],
	loads: [
		__("Show loads in transit and when they deliver."),
		__("Which loads picking up tomorrow have no carrier?"),
		__("List loads missing proof of delivery."),
	],
	carriers: [
		__("Which carriers need a compliance review?"),
		__("Whose insurance ends in the next 30 days?"),
		__("Show Blocked carriers and why."),
	],
	customers: [
		__("Find a customer and show the credit they have left."),
		__("Find the customer we bill in Dallas."),
		__("Preview a new customer from this email signature."),
	],
	facilities: [
		__("Find our facilities in Texas."),
		__("Preview a new facility from this address."),
		__("Which facilities need an appointment for delivery?"),
	],
}

/** A record page's prompts name the record, since an AI client can't see the page: {0} is "load L-00042" or
 * "carrier Coastline Carriers (ID 01a2…)"; the tools take the ID. */
const RECORD_PROMPTS: Record<string, string[]> = {
	load: [
		__("What's missing on {0}?"),
		__("Which carriers fit {0}, and at what rate?"),
		__("Preview moving {0} to Dispatched."),
	],
	carrier: [
		__("Why is {0} in review?"),
		__("Is the insurance of {0} current?"),
		__("What changed in the compliance of {0}?"),
	],
	customer: [
		__("How much credit does {0} have left?"),
		__("Show the open loads of {0}."),
		__("Preview raising the credit limit of {0}."),
	],
	facility: [
		__("When is {0} open this week?"),
		__("How long did drivers wait at {0} in the last 90 days?"),
		__("Preview changing the dock notes of {0}."),
	],
}
const RECORD_PARAM: Record<string, string> = {
	load: "loadRef",
	carrier: "carrierId",
	customer: "customerId",
	facility: "facilityId",
}
const RECORD_NOUN: Record<string, string> = {
	load: __("load {0}"),
	carrier: __("carrier {0}"),
	customer: __("customer {0}"),
	facility: __("facility {0}"),
}

/** How a prompt names the open record: a load by its number; others by title and ID, or the ID alone. */
export function recordSubject(route: string, id: string, title?: string | null): string {
	const named = route === "load" || !title || title === id ? id : `${title} (ID ${id})`
	return (RECORD_NOUN[route] ?? "{0}").replace("{0}", named)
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

export function pagePrompts(
	route: string | null | undefined,
	params: Record<string, unknown> = {},
	title?: string | null,
): string[] {
	const name = route ?? ""
	const id = RECORD_PARAM[name] ? params[RECORD_PARAM[name]] : undefined
	if (RECORD_PROMPTS[name] && typeof id === "string" && id) {
		const subject = recordSubject(name, id, title)
		return RECORD_PROMPTS[name].map((p) => p.replace("{0}", subject))
	}
	return PROMPTS[name] ?? PROMPTS.home
}

/** Frappe serves MCP on the same site: the address the person is using now. */
export function mcpUrl(origin: string = window.location.origin): string {
	return `${origin.replace(/\/$/, "")}/api/v2/mcp`
}

export function claudeCodeCommand(url: string): string {
	return `claude mcp add --transport http vecto ${url}`
}
