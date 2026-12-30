/// <reference types="vite/client" />

export type Boot = {
	user: string
	full_name: string
	roles: string[]
	site_name: string
	vecto_version: string
	build?: string | null // the deployed SPA build (brief 0039)
	date_format: string
	time_format: string
	// The site's time zone (System Settings): server datetimes carry no offset and are read in it.
	time_zone?: string | null
	currency: string | null
	default_weight_uom: string | null
	can_create_load: boolean
	can_create_customer: boolean
	can_edit_credit: boolean
	can_create_carrier: boolean
	carrier_lookup?: boolean
	can_create_facility?: boolean
	// The map the SPA draws (brief 0035): OpenFreeMap unless TMS Settings names another MapLibre style.
	map?: { style_url: string; provider: string }
	// The assistant panel until chat ships: is Frappe's MCP on, and how many Vecto tools read and write
	assistant?: { mcp_enabled: boolean; oauth_registration: boolean; reads: number; writes: number }
	default_space: string
	load_types: string[]
	stop_types: string[]
	location_types?: string[]
	appointment_rules?: { delivery: string[]; pickup: string[] } // TMS Location's Select options
	number_format: string
	company: string | null
	member_count: number
	socketio_port?: number | null // on a dev server only (brief 0031)
	refresh_interval?: number // seconds between reads when realtime is down
	lang: string
	translations: Record<string, string>
}

declare global {
	interface Window {
		vecto_boot?: Boot
		csrf_token?: string
	}
}

declare module "*.vue" {
	import type { DefineComponent } from "vue"
	const component: DefineComponent<object, object, unknown>
	export default component
}
