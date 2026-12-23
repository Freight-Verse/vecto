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
	load: [
		__("What's missing on this load?"),
		__("Which carriers fit this load, and at what rate?"),
		__("Preview moving this load to Dispatched."),
	],
	carriers: [
		__("Which carriers need a compliance review?"),
		__("Whose insurance ends in the next 30 days?"),
		__("Show Blocked carriers and why."),
	],
	carrier: [
		__("Why is this carrier in review?"),
		__("Is this carrier's insurance current?"),
		__("What changed in this carrier's compliance?"),
	],
	customers: [
		__("Find a customer and show the credit they have left."),
		__("Find the customer we bill in Dallas."),
		__("Preview a new customer from this email signature."),
	],
	customer: [
		__("How much credit does this customer have left?"),
		__("Show this customer's open loads."),
		__("Preview raising this customer's credit limit."),
	],
	facilities: [
		__("Find our facilities in Texas."),
		__("Preview a new facility from this address."),
		__("Which facilities need an appointment for delivery?"),
	],
	facility: [
		__("When is this facility open this week?"),
		__("How long did drivers wait here in the last 90 days?"),
		__("Preview changing the dock notes here."),
	],
}

export function pagePrompts(route: string | null | undefined): string[] {
	return PROMPTS[route ?? ""] ?? PROMPTS.home
}

/** Frappe serves MCP on the same site: the address the person is using now. */
export function mcpUrl(origin: string = window.location.origin): string {
	return `${origin.replace(/\/$/, "")}/api/v2/mcp`
}

export function claudeCodeCommand(url: string): string {
	return `claude mcp add --transport http vecto ${url}`
}
