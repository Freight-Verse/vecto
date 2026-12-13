import frappeUIPreset from "frappe-ui/tailwind"

// Brand tokens (docs/BRAND.md) as `vecto-*` colours; values live in src/styles/tokens.css.
const v = (name) => `var(--v-${name})`
export default {
	presets: [frappeUIPreset],
	content: ["./index.html", "./src/**/*.{vue,js,ts}", "./node_modules/frappe-ui/src/**/*.{vue,js,ts}"],
	theme: {
		extend: {
			fontFamily: {
				sans: ["Inter", "system-ui", "sans-serif"],
				mono: ["JetBrains Mono", "ui-monospace", "monospace"],
			},
			boxShadow: { overlay: v("shadow-overlay") },
			// Shell sizes from the Design canvas (brief 0010).
			spacing: {
				sidebar: "220px",
				rail: "52px",
				row: "30px",
				crumb: "26px",
				profile: "38px",
				avatar: "22px",
				marker: "3px",
				"marker-inset": "7px",
			},
			fontSize: { "2xs": ["10px", "14px"] },
			colors: {
				vecto: Object.fromEntries(
					[
						"paper", "surface", "raised", "overlay", "hover", "line", "line-strong", "ink", "ink-secondary",
						"ink-muted", "primary", "on-primary", "signal", "signal-text", "signal-tint", "signal-tint-ink",
						"success", "success-tint", "success-ink", "warning", "warning-tint", "warning-ink",
						"danger", "danger-tint", "danger-ink", "info", "info-tint", "info-ink",
					].map((name) => [name, v(name)]),
				),
			},
		},
	},
}
