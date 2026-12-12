// Shapes returned by vecto.api.load.* (see their docstrings).
export type LoadItem = {
	name: string
	load_number: string
	status: string
	status_category: string | null
	shipper_title: string | null
	origin_title: string | null
	destination_title: string | null
	pickup_date: string | null
	delivery_date: string | null
	assigned_carrier_title: string | null
	url: string
}

export type SearchResult = { items: LoadItem[]; next_cursor: string | null; has_more: boolean }

export type Transition = { status: string; category: string; color: string | null; requires_reason: boolean }

export type LoadSummary = LoadItem & {
	docstatus: number
	load_type: string | null
	commodity: string | null
	weight: number | null
	pieces: number | null
	po_number: string | null
	stops: { sequence: number; stop_type: string; location: string; scheduled_datetime: string | null }[]
	total_sell: number
	total_buy: number
	margin: number
	currency: string | null
	recent_status_log: { timestamp: string; status: string; source: string | null; updated_by: string }[]
	allowed_transitions: Transition[]
}

export type TransitionResult = {
	ok: boolean
	dry_run: boolean
	replayed: boolean
	from_status: string
	to_status: string
	from_category: string | null
	to_category: string | null
	preview: { changes: { field: string; from: unknown; to: unknown }[] } | null
}

export const STATUS_CATEGORIES = [
	"Draft",
	"Planning",
	"Tendering",
	"Covered",
	"Dispatched",
	"In Transit",
	"Delivered",
	"Billing",
	"Closed",
	"Cancelled",
] as const
