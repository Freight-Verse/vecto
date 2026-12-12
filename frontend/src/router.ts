import { createRouter, createWebHistory } from "vue-router"

export default createRouter({
	history: createWebHistory("/vecto"),
	routes: [
		{ path: "/", name: "home", component: () => import("@/pages/Home.vue") },
		{ path: "/:pathMatch(.*)*", name: "not-found", component: () => import("@/pages/NotFound.vue") },
	],
})
