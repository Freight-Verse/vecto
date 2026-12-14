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
	equipment_type: string | null
	miles: number | null
	weight: number | null
	weight_uom: string | null
	url: string
}

// Extra fields `vecto.api.load.search` returns for list rows (brief 0012).
export type LoadRow = LoadItem & {
	load_type: string | null
	dispatcher: string | null
	dispatcher_title: string | null
	po_number: string | null
	total_sell: number | null
	total_buy: number | null
	margin: number | null
	margin_pct: number | null
	modified: string
}

export type SearchResult = { items: LoadRow[]; total: number; next_cursor: string | null; has_more: boolean }

export type Transition = { status: string; category: string; color: string | null; requires_reason: boolean }

export type LoadSummary = LoadItem & {
	docstatus: number
	load_type: string | null
	commodity: string | null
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
