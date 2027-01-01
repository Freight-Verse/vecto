import { createRouter, createWebHistory } from "vue-router"

const SpacePage = () => import("@/pages/SpacePage.vue")

export default createRouter({
	history: createWebHistory("/vecto"),
	routes: [
		// Pages come from the Space (ADR-0010, brief 0023). These older URLs keep working: each shows the Space page
		// whose legacy_path matches; which component it holds is configuration, not code.
		{ path: "/", name: "home", component: SpacePage, props: { legacyPath: "/" } },
		{ path: "/loads", name: "loads", component: SpacePage, props: { legacyPath: "/loads" } },
		{ path: "/customers", name: "customers", component: SpacePage, props: { legacyPath: "/customers" } },
		{ path: "/carriers", name: "carriers", component: SpacePage, props: { legacyPath: "/carriers" } },
		{ path: "/facilities", name: "facilities", component: SpacePage, props: { legacyPath: "/facilities" } },
		{ path: "/dispatch", name: "dispatch", component: SpacePage, props: { legacyPath: "/dispatch" } },
		// Sales: Quotes (brief 0041 part 3a) and Rate Sheets (part 1b).
		{ path: "/quotes", name: "quotes", component: SpacePage, props: { legacyPath: "/quotes" } },
		{ path: "/reports", name: "reports", component: SpacePage, props: { legacyPath: "/reports" } },
		// Intake: incoming email and uploads, read by Vecto AI and filed with one Confirm (brief 0046 part 3).
		{ path: "/intake", name: "intake", component: SpacePage, props: { legacyPath: "/intake" } },
		// Vecto AI on its own page: chats, the chat and what it's working on (brief 0049 part 3).
		{ path: "/ai", name: "ai", component: SpacePage, props: { legacyPath: "/ai" } },
		// Admin: EDI messages with trading partners (brief 0047 part 2).
		{ path: "/edi", name: "edi", component: SpacePage, props: { legacyPath: "/edi" } },
		// Admin: every call to a Vecto tool, by people and AI clients (brief 0048 part 2).
		{
			path: "/ai-audit-log",
			name: "ai-audit-log",
			component: SpacePage,
			props: { legacyPath: "/ai-audit-log" },
		},
		// Operations: OS&D and cargo claims (brief 0044 part 2).
		{ path: "/claims", name: "claims", component: SpacePage, props: { legacyPath: "/claims" } },
		// Operations: customer orders split into loads (brief 0045).
		{ path: "/shipments", name: "shipments", component: SpacePage, props: { legacyPath: "/shipments" } },
		// Operations: loads at risk (brief 0042 part 3).
		{ path: "/exceptions", name: "exceptions", component: SpacePage, props: { legacyPath: "/exceptions" } },
		{
			path: "/rate-sheets",
			name: "rate-sheets",
			component: SpacePage,
			props: { legacyPath: "/rate-sheets" },
		},
		// Finance: the Billing Queue (brief 0040) and pending charges across loads (brief 0038 part 2).
		{ path: "/billing", name: "billing", component: SpacePage, props: { legacyPath: "/billing" } },
		{
			path: "/freight-bills",
			name: "freight-bills",
			component: SpacePage,
			props: { legacyPath: "/freight-bills" },
		},
		{ path: "/charges", name: "charges", component: SpacePage, props: { legacyPath: "/charges" } },
		// Settings (brief 0037): one Space page per section.
		{ path: "/settings", name: "settings", component: SpacePage, props: { legacyPath: "/settings" } },
		{
			path: "/settings/numbers",
			name: "settings-numbers",
			component: SpacePage,
			props: { legacyPath: "/settings/numbers" },
		},
		{
			path: "/settings/documents",
			name: "settings-documents",
			component: SpacePage,
			props: { legacyPath: "/settings/documents" },
		},
		{
			path: "/settings/charge-codes",
			name: "settings-charge-codes",
			component: SpacePage,
			props: { legacyPath: "/settings/charge-codes" },
		},
		{
			path: "/settings/bill-statuses",
			name: "settings-bill-statuses",
			component: SpacePage,
			props: { legacyPath: "/settings/bill-statuses" },
		},
		{
			path: "/settings/exception-types",
			name: "settings-exception-types",
			component: SpacePage,
			props: { legacyPath: "/settings/exception-types" },
		},
		{
			path: "/settings/exception-reasons",
			name: "settings-exception-reasons",
			component: SpacePage,
			props: { legacyPath: "/settings/exception-reasons" },
		},
		{
			path: "/settings/shipment-order-statuses",
			name: "settings-shipment-order-statuses",
			component: SpacePage,
			props: { legacyPath: "/settings/shipment-order-statuses" },
		},
		{
			path: "/settings/ai-models",
			name: "settings-ai-models",
			component: SpacePage,
			props: { legacyPath: "/settings/ai-models" },
		},
		{
			path: "/settings/my-ai-models",
			name: "settings-my-ai-models",
			component: SpacePage,
			props: { legacyPath: "/settings/my-ai-models" },
		},
		{
			path: "/settings/suggested-actions",
			name: "settings-suggested-actions",
			component: SpacePage,
			props: { legacyPath: "/settings/suggested-actions" },
		},
		{
			path: "/settings/ai-usage",
			name: "settings-ai-usage",
			component: SpacePage,
			props: { legacyPath: "/settings/ai-usage" },
		},
		{
			path: "/settings/my-ai-usage",
			name: "settings-my-ai-usage",
			component: SpacePage,
			props: { legacyPath: "/settings/my-ai-usage" },
		},
		{
			path: "/settings/trading-partners",
			name: "settings-trading-partners",
			component: SpacePage,
			props: { legacyPath: "/settings/trading-partners" },
		},
		{
			path: "/settings/claim-statuses",
			name: "settings-claim-statuses",
			component: SpacePage,
			props: { legacyPath: "/settings/claim-statuses" },
		},
		{
			path: "/settings/quote-statuses",
			name: "settings-quote-statuses",
			component: SpacePage,
			props: { legacyPath: "/settings/quote-statuses" },
		},
		{
			path: "/settings/fuel",
			name: "settings-fuel",
			component: SpacePage,
			props: { legacyPath: "/settings/fuel" },
		},
		{
			path: "/settings/layouts",
			name: "settings-layouts",
			component: SpacePage,
			props: { legacyPath: "/settings/layouts" },
		},
		{
			path: "/settings/vecto",
			name: "settings-vecto",
			component: SpacePage,
			props: { legacyPath: "/settings/vecto" },
		},
		{
			path: "/settings/compliance",
			name: "settings-compliance",
			component: SpacePage,
			props: { legacyPath: "/settings/compliance" },
		},
		{
			path: "/s/:spaceId/p/:pageSlug",
			name: "space-page",
			component: SpacePage,
			props: true,
		},
		// The Carrier Form; `tab` opens a tab directly: /carriers/<id>/documents (brief 0022).
		{
			path: "/carriers/:carrierId/:tab?",
			name: "carrier",
			component: () => import("@/pages/CarrierPage.vue"),
			props: true,
		},
		// The Facility Form (brief 0035).
		{
			path: "/facilities/:facilityId",
			name: "facility",
			component: () => import("@/pages/FacilityPage.vue"),
			props: true,
		},
		// The Customer Form; `tab` opens a tab directly: /customers/<id>/credit (brief 0021).
		{
			path: "/customers/:customerId/:tab?",
			name: "customer",
			component: () => import("@/pages/CustomerPage.vue"),
			props: true,
		},
		// A Freight Bill: its audit, Approve, Dispute and the corrected bill (brief 0040 part 2b).
		{
			path: "/freight-bills/:billRef",
			name: "freight-bill",
			component: () => import("@/pages/FreightBillPage.vue"),
			props: true,
		},
		// A Shipment Order: its stops, loads and the split into loads (brief 0045).
		{
			path: "/shipments/:orderRef",
			name: "shipment",
			component: () => import("@/pages/ShipmentOrderPage.vue"),
			props: true,
		},
		// An EDI message: raw X12 beside what Vecto read, its checks, Reprocess and the 990 (brief 0047 part 2).
		{
			path: "/edi/:messageRef",
			name: "edi-message",
			component: () => import("@/pages/EdiMessagePage.vue"),
			props: true,
		},
		// An AI Audit Log entry: What Changed, arguments and result, and its preview-then-confirm chain (brief 0048).
		{
			path: "/ai-audit-log/:entryRef",
			name: "ai-audit-entry",
			component: () => import("@/pages/AiAuditEntry.vue"),
			props: true,
		},
		// A Claim: amounts, evidence, who pays, filing with the carrier and payments (brief 0044 part 2).
		{
			path: "/claims/:claimRef",
			name: "claim",
			component: () => import("@/pages/ClaimPage.vue"),
			props: true,
		},
		// A Quote: its lane, price sources, charges and pricing, saved with a preview (brief 0041 part 3a).
		{
			path: "/quotes/:quoteRef",
			name: "quote",
			component: () => import("@/pages/QuotePage.vue"),
			props: true,
		},
		// A Rate Sheet: its lines, Test a Lane and every change with a preview (brief 0041 part 1b).
		{
			path: "/rate-sheets/:sheetRef",
			name: "rate-sheet",
			component: () => import("@/pages/RateSheetPage.vue"),
			props: true,
		},
		// The Load Form; `tab` opens a tab directly: /loads/L-00042/tender, /loads/L-00042/billing.
		{
			path: "/loads/:loadRef/:tab?",
			name: "load",
			component: () => import("@/pages/LoadPage.vue"),
			props: true,
		},
		{ path: "/:pathMatch(.*)*", name: "not-found", component: () => import("@/pages/NotFound.vue") },
	],
})
