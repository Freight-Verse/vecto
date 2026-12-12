import { createRouter, createWebHistory } from "vue-router"

export default createRouter({
	history: createWebHistory("/vecto"),
	routes: [
		{ path: "/", name: "home", component: () => import("@/pages/Home.vue") },
		{ path: "/loads", name: "loads", component: () => import("@/pages/Loads.vue") },
		{ path: "/loads/:loadRef", name: "load", component: () => import("@/pages/LoadPage.vue"), props: true },
		{ path: "/:pathMatch(.*)*", name: "not-found", component: () => import("@/pages/NotFound.vue") },
	],
})
