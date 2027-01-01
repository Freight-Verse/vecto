import type { Component } from "vue"

// Vecto's own components (ADR-0010, brief 0023): the frontend half of vecto/ui/manifests/vecto.json. Each ID maps
// to its Vue component, loaded when a block shows it. Other apps' components arrive with extension loading (phase 6);
// until then their blocks show "Component unavailable".
export const CORE_COMPONENTS: Record<string, () => Promise<Component>> = {
	"vecto.load.categories": () => import("@/components/loads/LoadCategories.vue"),
	"vecto.load.attention": () => import("@/components/loads/LoadAttention.vue"),
	"vecto.load.today": () => import("@/components/loads/LoadToday.vue"),
	"vecto.load.list": () => import("@/pages/Loads.vue"),
	"vecto.load.summary": () => import("@/components/loads/LoadSummary.vue"),
	"vecto.customer.list": () => import("@/pages/Customers.vue"),
	"vecto.carrier.list": () => import("@/pages/Carriers.vue"),
	"vecto.facility.list": () => import("@/pages/Facilities.vue"),
	"vecto.dispatch.board": () => import("@/pages/DispatchBoard.vue"),
	"vecto.charge.pending": () => import("@/pages/ChargesToApprove.vue"),
	"vecto.billing.queue": () => import("@/pages/BillingQueue.vue"),
	"vecto.billing.freight_bills": () => import("@/pages/FreightBills.vue"),
	"vecto.reports": () => import("@/pages/Reports.vue"),
	"vecto.rating.quotes": () => import("@/pages/Quotes.vue"),
	"vecto.claims.list": () => import("@/pages/Claims.vue"),
	"vecto.edi.list": () => import("@/pages/EdiMessages.vue"),
	"vecto.audit.list": () => import("@/pages/AiAuditLog.vue"),
	"vecto.ai.page": () => import("@/pages/VectoAi.vue"),
	"vecto.intake.inbox": () => import("@/pages/Intake.vue"),
	"vecto.shipments.list": () => import("@/pages/Shipments.vue"),
	"vecto.rating.rate_sheets": () => import("@/pages/RateSheets.vue"),
	"vecto.settings.compliance": () => import("@/pages/SettingsCompliance.vue"),
	"vecto.settings.statuses": () => import("@/pages/settings/SettingsStatuses.vue"),
	"vecto.settings.numbers": () => import("@/pages/settings/SettingsNumbers.vue"),
	"vecto.settings.documents": () => import("@/pages/settings/SettingsDocuments.vue"),
	"vecto.settings.charge_codes": () => import("@/pages/settings/SettingsChargeCodes.vue"),
	"vecto.settings.bill_statuses": () => import("@/pages/settings/SettingsBillStatuses.vue"),
	"vecto.settings.quote_statuses": () => import("@/pages/settings/SettingsQuoteStatuses.vue"),
	"vecto.settings.claim_statuses": () => import("@/pages/settings/SettingsClaimStatuses.vue"),
	"vecto.settings.trading_partners": () => import("@/pages/settings/SettingsTradingPartners.vue"),
	"vecto.settings.ai_models": () => import("@/pages/settings/SettingsAiModels.vue"),
	"vecto.settings.my_ai_models": () => import("@/pages/settings/SettingsMyAiModels.vue"),
	"vecto.settings.suggested_actions": () => import("@/pages/settings/SettingsSuggestedActions.vue"),
	"vecto.settings.ai_usage": () => import("@/pages/settings/SettingsAiUsage.vue"),
	"vecto.settings.my_ai_usage": () => import("@/pages/settings/SettingsMyAiUsage.vue"),
	"vecto.settings.shipment_order_statuses": () =>
		import("@/pages/settings/SettingsShipmentOrderStatuses.vue"),
	"vecto.tracking.exceptions": () => import("@/pages/Exceptions.vue"),
	"vecto.settings.exception_types": () => import("@/pages/settings/SettingsExceptionTypes.vue"),
	"vecto.settings.exception_reasons": () => import("@/pages/settings/SettingsExceptionReasons.vue"),
	"vecto.settings.fuel": () => import("@/pages/settings/SettingsFuel.vue"),
	"vecto.settings.layouts": () => import("@/pages/settings/SettingsLayouts.vue"),
	"vecto.settings.vecto": () => import("@/pages/settings/SettingsVecto.vue"),
}

export function hasComponent(id: string): boolean {
	return id in CORE_COMPONENTS
}
