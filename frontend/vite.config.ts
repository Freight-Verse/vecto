/// <reference types="vitest/config" />
import { defineConfig } from "vite"
import vue from "@vitejs/plugin-vue"
import frappeui from "frappe-ui/vite"
import fs from "fs"
import path from "path"

// Builds into vecto/public/frontend and copies index.html to vecto/www/vecto.html (brief 0008).
export default defineConfig({
	plugins: [
		vue(),
		frappeui({
			frontendRoute: "/vecto",
			buildConfig: { indexHtmlPath: "../vecto/www/vecto.html" },
		}),
	],
	server: { port: 8086, proxy: proxyOptions(), allowedHosts: true },
	resolve: { alias: { "@": path.resolve(__dirname, "src") } },
	build: { rollupOptions: { output: { manualChunks: { "frappe-ui": ["frappe-ui"] } } } },
	optimizeDeps: { include: ["frappe-ui > feather-icons", "tailwind.config.js"] },
	test: { setupFiles: ["src/test-setup.ts"] },
})

// `yarn dev` proxies Frappe routes to the bench web server for the site in the Host header.
function proxyOptions() {
	const file = path.resolve(__dirname, "../../../sites/common_site_config.json")
	const port = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, "utf8")).webserver_port || 8000 : 8000
	return {
		"^/(app|login|api|assets|files|private)": {
			target: `http://127.0.0.1:${port}`,
			ws: true,
			router: (req: { headers: { host: string } }) => `http://${req.headers.host.split(":")[0]}:${port}`,
		},
	}
}
