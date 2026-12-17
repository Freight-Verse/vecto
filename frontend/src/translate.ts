// Translation for every SPA label, the Frappe way: __("Open Load"), __("{0} Selected", [n]), optional context.
// The dictionary is the user's language plus Desk's Translation records (boot data), so admins can translate or
// rename any label without a code change. Untranslated text falls back to itself.
import type { App } from "vue"

let messages: Record<string, string> =
	(typeof window !== "undefined" && window.vecto_boot?.translations) || {}

export function setTranslations(dictionary: Record<string, string> | undefined | null) {
	messages = dictionary || {}
}

export function __(text: string, replace?: (string | number)[] | null, context?: string): string {
	let out = (context && messages[`${text}:${context}`]) || messages[text] || text
	replace?.forEach((value, i) => {
		out = out.split(`{${i}}`).join(String(value))
	})
	return out
}

export const translation = {
	install(app: App) {
		app.config.globalProperties.__ = __
	},
}

declare module "vue" {
	interface ComponentCustomProperties {
		__: typeof __
	}
}
