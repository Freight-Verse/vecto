import type { LoadCharges } from "@/modules/charges"
// Shapes returned by vecto.api.load.* (see their docstrings).
import type { Missing } from "@/loadMissing"
import type { MarginBand, TenderCounter } from "@/marginBand"
import type { VectoError } from "@/api"
import type { ComplianceCheck } from "@/complianceGate"
import type { RefreshMode } from "@/realtime/live"

export type LoadItem = {
	name: string
	load_number: string
	shipper: string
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
	currency: string | null
	modified: string
}

export type SearchResult = { items: LoadRow[]; total: number; next_cursor: string | null; has_more: boolean }

export type Transition = {
	status: string
	category: string
	color: string | null
	requires_reason: boolean
	billable: boolean // a cancellation status that can still be invoiced
}

export type LoadStop = {
	name: string
	sequence: number
	stop_type: string
	location: string
	location_title: string | null
	location_place: string | null
	// Stop times are in this facility time zone (brief 0018), e.g. America/Chicago, shown as CST.
	time_zone: string | null
	time_zone_abbr: string | null
	scheduled_datetime: string | null
	window_start: string | null
	window_end: string | null
	appointment_status: string | null
	appointment_category: "Not Needed" | "Needed" | "Requested" | "Confirmed" | null
	actual_datetime: string | null // arrival
	actual_departure: string | null
	contact_name: string | null
	contact_phone: string | null
	instructions: string | null
}

export type LoadTender = {
	name: string
	tender_number: string
	carrier: string
	carrier_title: string | null
	offered_rate: number | null
	status: string
	expiry_datetime: string | null
	// brief 0033: the load's margin at this tender's rate, its band, and its counters, oldest first
	margin?: number | null
	margin_pct?: number | null
	margin_band?: MarginBand | null
	counters?: TenderCounter[]
}

// vecto.api.load.overview and vecto.api.load.attention: Home (brief 0025).
export type LoadOverview = {
	by_category: { category: string; count: number }[]
	today: { date: string; pickups: number; deliveries: number; at_risk: number }
}
export type AttentionItem = {
	code: string
	severity: "danger" | "warning"
	message: string
	detail: string | null
	action: "tender" | "carrier" | "billing" // where it is fixed
	load: string | null
	load_number: string | null
	carrier: string | null
	carrier_title: string | null
}
export type LoadAttention = { items: AttentionItem[]; total: number }

export type LoadSummary = LoadItem & {
	assigned_carrier: string | null
	modified: string
	creation: string
	editable: boolean
	can_tender: boolean
	can_dispatch: boolean
	can_record_stop_time: boolean // In Transit on: arrival and departure per stop
	can_invoice: boolean
	/** Why Create Sales Invoice is held: NO_POD, NO_CUSTOMER_RATE (brief 0040); empty when it isn't. */
	invoice_blocked?: { code: string; message: string; hint?: string | null }[]
	can_bill_carrier: boolean
	can_open_invoices: boolean
	can_submit_invoice: boolean
	can_submit_bill: boolean
	customer_credit: CustomerCredit | null // the customer's credit, to warn near or over the limit (brief 0021)
	invoices: LoadInvoice[]
	charges: LoadCharges // brief 0038 part 2
	trailer_number: string | null
	assigned_driver_phone: string | null
	dispatcher: string | null
	dispatcher_title: string | null
	assigned_driver: string | null
	assigned_driver_title: string | null
	assigned_vehicle: string | null
	assigned_vehicle_title: string | null
	load_type: string | null
	commodity: string | null
	pieces: number | null
	po_number: string | null
	shipment_order?: string | null
	shipment_number?: string | null
	stops: LoadStop[]
	total_sell: number
	total_buy: number
	margin: number
	margin_pct: number
	currency: string | null
	tenders: LoadTender[]
	trips: { name: string; trip_number: string; status: string; trip_date: string | null }[]
	recent_status_log: { timestamp: string; status: string; source: string | null; updated_by: string }[]
	allowed_transitions: Transition[]
	blocked_transitions: { category: string; reason: string }[]
	missing: Missing | null // brief 0032; null when the user can't read the load's facts
	pod_received: 0 | 1
	margin_band: MarginBand | null // brief 0033; null without a carrier cost or a sell rate
}

// One change in a version: a field, a stop's field (`row`), or a row added or removed (`event`, `name`: what it is).
export type ActivityChange = {
	field: string
	label: string
	from: unknown
	to: unknown
	row: number | null
	event?: "added" | "removed"
	name?: string | null
}
// vecto.api.load.activity, newest first.
export type ActivityEvent = { at: string; by: string | null; by_title: string | null } & (
	| { kind: "status"; status: string; source: string | null; notes: string | null }
	| {
			kind: "change"
			changes: ActivityChange[]
	  }
	| { kind: "comment"; text: string }
)

export type TransitionResult = {
	ok: boolean
	dry_run: boolean
	replayed: boolean
	from_status: string
	to_status: string
	from_category: string | null
	to_category: string | null
	preview: { changes: { field: string; from: unknown; to: unknown }[] } | null
	// The compliance gate on a move into Dispatched (brief 0028)
	compliance_check?: ComplianceCheck | null
	warnings?: VectoError[]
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

// A load's ERPNext invoice (brief 0020): Sales Invoice for the customer, Purchase Invoice for the carrier.
export type LoadInvoice = {
	doctype: "Sales Invoice" | "Purchase Invoice"
	name: string
	status: string
	docstatus: 0 | 1 | 2
	party: string | null
	posting_date: string
	grand_total: number
	outstanding_amount: number
	currency: string
	url: string | null // null for a summary (no invoice access)
	summary_only?: boolean
	vecto_supplemental?: 0 | 1 // charges approved after the main invoice was submitted (brief 0038)
}

// `vecto.api.customer.search` rows (brief 0021). Money is in `currency`, the customer's billing currency.
export type CreditStatus = "good" | "near" | "over" | "none"
export type CustomerRow = {
	name: string
	shipper_name: string
	customer_code: string | null
	billing_city: string | null
	billing_state: string | null
	payment_terms: string | null
	erpnext_customer: string | null
	currency: string | null
	credit_limit: number | null
	credit_used: number
	credit_percent: number | null
	credit_status: CreditStatus
	open_loads: number
	revenue_90d: number
	last_pickup: string | null
	url: string
}
export type CustomerSearchResult = {
	items: CustomerRow[]
	total: number
	next_cursor: string | null
	has_more: boolean
}

// `vecto.api.customer.credit` (brief 0021): warn only.
export type CustomerCredit = {
	currency: string | null
	limit: number | null
	open_loads: number
	unpaid_invoices: number
	used: number
	available: number | null
	percent: number | null
	status: CreditStatus
	warning_percent: number
	open_load_count: number
	other_currency_loads: number
	other_currency_invoices: number
}
export type CustomerContact = {
	name?: string
	contact_name: string | null
	phone: string | null
	email: string | null
	role: string | null
}
export type CustomerAddress = {
	name?: string
	label: string | null
	address_line_1: string | null
	city: string | null
	state: string | null
	zip: string | null
	is_default: 0 | 1
}
// `vecto.api.customer.get`.
export type CustomerDetail = CustomerRow & {
	phone: string | null
	email: string | null
	billing_address_line_1: string | null
	billing_zip: string | null
	erpnext_customer_title: string | null
	portal_user: string | null
	portal_user_title: string | null
	contacts: CustomerContact[]
	shipping_addresses: CustomerAddress[]
	credit: CustomerCredit
	last_90_days: {
		loads: number
		revenue: number
		currency: string | null
		average_margin_pct: number | null
		on_time_pct: number | null
	}
	top_lanes: { origin_title: string | null; destination_title: string | null; loads: number }[]
	recent_loads: LoadRow[]
	activity: ActivityEvent[]
	modified: string
	editable: boolean
	can_edit_credit: boolean
}

// `vecto.api.ui.space` (ADR-0010, brief 0023): a Space as the current user sees it.
export type BlockState = "ok" | "no_access" | "needs_update" | "unavailable" | "needs_context"
// Where a block's record comes from (ADR-0010 §6, brief 0024).
export type BlockBinding =
	{ from: "block"; instance: string } | { from: "route" } | { from: "record"; doctype: string; name: string }
export type SpaceBlock = {
	instance: string
	component: string
	version: string
	layout: { x: number; y: number; w: number; h?: number }
	config: Record<string, unknown>
	bindings: { record?: BlockBinding }
	takes: string[] // record types it accepts
	refresh?: RefreshMode[] // the modes its component supports (brief 0031)
	state: BlockState
	message: string | null // why, for needs_context
	title: string | null
	app: string
	component_version: string | null
}
export type SpacePage = {
	id: string
	slug: string
	title: string
	legacy_path?: string
	blocks: SpaceBlock[]
}
export type SpaceNavItem = {
	id: string
	label: string
	icon?: string
	page: string
	roles?: string[]
	count?: string
}
export type Space = {
	id: string
	title: string
	icon?: string
	is_standard: boolean
	modified: string
	navigation: { section: string | null; items: SpaceNavItem[] }[]
	pages: SpacePage[]
}

// `vecto.api.carrier.*` (brief 0022): manual compliance, and the FMCSA check (brief 0027).
export type ComplianceState = "compliant" | "warning" | "review" | "blocked"
export type CarrierRow = {
	name: string
	carrier_name: string
	status: string
	mc_number: string | null
	dot_number: string | null
	compliance: ComplianceState
	compliance_reasons: string[]
	insurance_expiry: string | null
	equipment: string[]
	home_base: string | null
	city: string | null
	state: string | null
	top_lane: string | null
	loads_90d: number
	on_time_pct: number | null
	contact_name: string | null
	phone: string | null
	last_compliance_check: string | null
	url: string
}
export type ComplianceReason = {
	code: string
	message: string
	field: string | null
	action?: "Block" | "Review" | "Warn"
	/** The policy rule that set it (brief 0030), e.g. "Auto Liability Below Minimum"; fixed rules have none. */
	rule?: string
	/** The region whose policy set it, and who last set that rule and when (board 191); one carrier only. */
	region?: string
	set_by_title?: string | null
	set_on?: string | null
}
export type RegistryCheck = {
	snapshot: string
	checked_at: string
	checked_by: string | null
	checked_by_title: string | null
	result: "Found" | "Not Found" | "Error"
	source: string
	reused_until: string | null
}
// A history row is a registry check or (brief 0030) a policy change that moved the carrier: result "Policy",
// snapshot null, and the event says which rules changed.
export type RegistryCheckRow = Omit<RegistryCheck, "snapshot" | "result"> & {
	snapshot: string | null
	result: RegistryCheck["result"] | "Policy"
	error_message: string | null
	// Against the Found check before it; null for the first Found check.
	changes: { field: string; from: unknown; to: unknown }[] | null
	// The Compliance Event this check made (brief 0029), else null.
	event: ComplianceEvent | null
}
export type ComplianceEvent = {
	name: string
	carrier: string
	region: string
	checked_at: string
	kinds: string[]
	changes: { field: string; from: unknown; to: unknown }[]
	state_before: ComplianceState
	state_after: ComplianceState
	// What changed, in one sentence; the date is in the System Settings format.
	message: string
	notified_count: number
	snapshot: string | null
	compliance_policy?: string | null
	/** "Policy change: Auto Liability Below Minimum, Off → Warn at $1,000,000"; null for a registry check. */
	policy_change?: string | null
}
export type CarrierCompliance = {
	state: ComplianceState
	reasons: ComplianceReason[]
	blocked_by: ComplianceReason | null
	last_check: RegistryCheck | null
	history: RegistryCheckRow[]
	registry_configured: boolean
	can_run_check: boolean
	registry_url: string | null
	insurance: Record<
		"auto" | "cargo",
		{ amount: number | null; expiry: string | null; days_left: number | null; state: string }
	>
	documents: {
		type: string
		required: boolean
		has_expiry: boolean
		on_file: boolean
		expiry: string | null
		state: string
	}[]
}
export type CarrierDetail = CarrierRow & {
	email: string | null
	address_line_1: string | null
	address_line_2: string | null
	zip_code: string | null
	notes: string | null
	authority_status: string
	safety_rating: string
	allowed_to_operate: "Not Checked" | "Yes" | "No"
	out_of_service: boolean
	auto_liability_amount: number | null
	auto_liability_expiry: string | null
	cargo_insurance_amount: number | null
	cargo_insurance_expiry: string | null
	compliance_detail: CarrierCompliance
	equipment_types: { name: string; equipment_type: string; units: number | null; notes: string | null }[]
	documents: {
		name: string
		document_type: string
		file: string | null
		expiry_date: string | null
		notes: string | null
	}[]
	erpnext_supplier: string | null
	portal_user: string | null
	summary: {
		loads_90d: number
		on_time_pct: number | null
		top_lane: string | null
		top_lanes: { lane: string; loads: number }[]
	}
	recent_loads: LoadRow[]
	activity: ActivityEvent[]
	modified: string
	editable: boolean
	can_edit_compliance: boolean
}

// `vecto.api.facility.search` (brief 0035). "Facility" is the UI word for TMS Location.
export type AppointmentRule = "Required" | "First Come, First Served"
export type FacilityRow = {
	name: string
	location_name: string
	location_type: string | null
	customer: string | null
	customer_title: string | null
	city: string | null
	state: string | null
	zip_code: string | null
	time_zone: string | null
	pickup_appointments: AppointmentRule | null
	delivery_appointments: AppointmentRule | null
	free_time_minutes: number
	latitude: number | null
	longitude: number | null
	stops_90d: number
	average_wait_minutes: number | null
	over_free_time_pct: number | null
	on_time_pct: number | null
	url: string
}
export type FacilityHours = {
	name?: string
	day: string
	receiving_from: string | null
	receiving_to: string | null
	shipping_from: string | null
	shipping_to: string | null
}
export type FacilityContact = {
	name?: string
	contact_name: string | null
	role: string | null
	phone: string | null
	email: string | null
}
export type FacilityDetail = FacilityRow & {
	address_line_1: string | null
	holiday_list: string | null
	booking_method: string | null
	booking_notice_hours: number | null
	late_after_minutes: number | null
	dock_notes: string | null
	notes: string | null
	hours: FacilityHours[]
	contacts: FacilityContact[]
	holidays: { date: string; description: string }[]
	last_90_days: {
		stops: number
		waits: number
		average_wait_minutes: number | null
		over_free_time_pct: number | null
		arrivals: number
		on_time_pct: number | null
	}
	activity: ActivityEvent[]
	modified: string
	editable: boolean
}
