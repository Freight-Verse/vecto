/// <reference types="vite/client" />

export type Boot = {
	user: string
	full_name: string
	roles: string[]
	site_name: string
	vecto_version: string
	date_format: string
	time_format: string
	currency: string | null
	default_weight_uom: string | null
	can_create_load: boolean
	can_create_customer: boolean
	can_edit_credit: boolean
	can_create_carrier: boolean
	carrier_lookup?: boolean
	default_space: string
	load_types: string[]
	stop_types: string[]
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
