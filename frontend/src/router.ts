import { createRouter, createWebHistory } from "vue-router"

export default createRouter({
	history: createWebHistory("/vecto"),
	routes: [
		{ path: "/", name: "home", component: () => import("@/pages/Home.vue") },
		{ path: "/loads", name: "loads", component: () => import("@/pages/Loads.vue") },
		{ path: "/customers", name: "customers", component: () => import("@/pages/Customers.vue") },
		// The Customer Form; `tab` opens a tab directly: /customers/<id>/credit (brief 0021).
		{
			path: "/customers/:customerId/:tab?",
			name: "customer",
			component: () => import("@/pages/CustomerPage.vue"),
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
